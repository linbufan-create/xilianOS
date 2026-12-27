// SPDX-License-Identifier: GPL-3.0-only
// Local adapter for libalpm 3.5.4. One trusted, local archive per
// invocation. No external helper, package script, recursive delete or overwrite.
#include <errno.h>
#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>
#include "transaction.h"
#include "archive_port.h"
#include "dbops.h"
#include "package.h"
#include "trans.h"
#include "util.h"

static struct pm_archive payload;
static char targets[PM_MAX_FILES][PATH_MAX];

const struct pm_archive *pm_payload(void) { return &payload; }
unsigned pm_payload_sum(unsigned index) {
  // A change detector only. No authenticity guarantees.
  const struct pm_entry *entry = &payload.entries[index];
  unsigned sum = 2166136261u;
  for (unsigned i = 0; i < entry->size; ++i)
    sum = (sum ^ payload.data[entry->offset + i]) * 16777619u;
  return sum;
}

// Only an initialized, single-user tree may be modified. The /tmp/<dir>
// form is used by the same i386 binary in isolated Linux comparison tests.
static int directory(const char *path) {
  struct stat st;
  return !lstat(path, &st) && S_ISDIR(st.st_mode);
}

int pm_root_valid(void) {
  const char *root = alpm_option_get_root(), *db = alpm_option_get_dbpath();
  char path[PATH_MAX];
  if (!root || !db || (strncmp(root, "/ram/", 5) && strncmp(root, "/tmp/", 5)) ||
      !strcmp(root, "/tmp/") || strlen(root) + 96 >= sizeof path) return 0;
  strcpy(path, root);
  for (char *start = path+1, *p; (p = strchr(start, '/')); start = p+1) {
    *p = 0;
    if (!*start || !strcmp(start, ".") || !strcmp(start, "..") || !directory(path)) return 0;
    *p = '/';
  }
  char *end = path + strlen(root);
  strcpy(end, "bin");
  if (!directory(path)) return 0;
  strcpy(end, "db");
  if (!directory(path)) return 0;
  strcpy(end, "db/");
  if (strcmp(path, db)) return 0;
  strcpy(end, "db/local");
  return directory(path);
}

pmpkg_t *pm_load_package(const char *filename, int full) {
  if (!full || pm_read_archive(filename, &payload) || !payload.count) {
    pm_errno = PM_ERR_PKG_INVALID;
    return NULL;
  }
  pmpkg_t *pkg = _alpm_pkg_new();
  if (!pkg) return NULL;
  pkg->ops = &default_pkg_ops;
  pkg->origin = PKG_FROM_FILE;
  pkg->infolevel = INFRQ_ALL;
  pkg->name = strdup(payload.name);
  pkg->version = strdup(payload.version);
  if (!pkg->name || !pkg->version) goto nomem;
  for (unsigned i = 0; i < payload.count; ++i) {
    const struct pm_entry *entry = &payload.entries[i];
    char *file = strdup(entry->file);
    if (!file) goto nomem;
    pkg->files = alpm_list_add(pkg->files, file);
    // 3.5.4 returns the old head unchanged if allocating a node fails.
    if (!pkg->files || alpm_list_last(pkg->files)->data != file) {
      free(file);
      goto nomem;
    }
    pkg->isize += entry->size;
  }
  pkg->name_hash = _alpm_hash_sdbm(pkg->name);
  return pkg;
nomem:
  _alpm_pkg_free(pkg);
  pm_errno = PM_ERR_MEMORY;
  return NULL;
}

static int fail(enum _pmerrno_t code) {
  pm_errno = code;
  return -1;
}

// Require relative, canonical ownership records even from other packages.
// Directory entries may end in a slash. Do not fold aliases during mutation.
static int canonical(const char *path) {
  if (!path || !*path) return 0;
  while (*path) {
    const char *end = strchr(path, '/');
    size_t len = end ? (size_t)(end - path) : strlen(path);
    if (!len || (path[0] == '.' && (len == 1 || (len == 2 && path[1] == '.')))) return 0;
    if (!end) break;
    path = end + 1;
  }
  return 1;
}

// A second owner is a conflict even if its payload has gone missing.
// Check every member against each cached file list before creating anything.
static int shared_file(pmpkg_t *pkg) {
  pmdb_t *db = alpm_option_get_localdb();
  pm_errno = 0;
  for (alpm_list_t *it = alpm_db_get_pkgcache(db); it; it = it->next) {
    if (it->data == pkg) continue;
    alpm_list_t *files = alpm_pkg_get_files(it->data);
    if (pm_errno) return 1;
    for (; files; files = files->next) {
      const char *other = files->data;
      if (!canonical(other)) return 1;
      for (unsigned i = 0; i < payload.count; ++i) {
        const char *file = payload.entries[i].file;
        size_t len = strlen(file);
        if (!strncmp(other, file, len) && (!other[len] || other[len] == '/')) return 1;
      }
    }
  }
  return pm_errno != 0;
}

// Keep the bytes until commit finishes so a later unlink failure can
// restore earlier members. No path in this snapshot comes from a script.
static int read_installed(unsigned i, const struct stat *st, unsigned offset) {
  if (!S_ISREG(st->st_mode) || st->st_nlink != 1 || st->st_size <= 0 ||
      st->st_size > (int)(sizeof payload.data - offset)) return -1;
  struct pm_entry *entry = &payload.entries[i];
  entry->offset = offset;
  entry->size = (unsigned)st->st_size;
  entry->mode = st->st_mode & 07777;
  int fd = open(targets[i], O_RDONLY);
  if (fd < 0) return -1;
  unsigned n = 0;
  while (n < entry->size) {
    int count = read(fd, payload.data + offset + n, entry->size - n);
    if (count <= 0) break;
    n += count;
  }
  char extra;
  int ok = n == entry->size && read(fd, &extra, 1) == 0;
  return close(fd) || !ok ? -1 : 0;
}

// Use the literal satisfier from libalpm for the prospective install and
// for every other package that could lose its provider during removal.
// No virtual providers or automatic dependency installation in this port.
static int check_dependencies(pmpkg_t *target, int adding) {
  pmdb_t *db = alpm_option_get_localdb();
  pm_errno = 0;
  alpm_list_t *cache = alpm_db_get_pkgcache(db);
  if (pm_errno) return -1;
  for (alpm_list_t *it = cache; it; it = it->next) {
    pmpkg_t *installed = it->data;
    struct pm_deps current;
    if (pm_db_read_deps(db, installed, &current)) return fail(PM_ERR_DB_OPEN);
    if (adding) continue;
    if (installed == target) {
      // Preserve the original dependencies for metadata checks and rollback.
      memcpy(&payload.deps, &current, sizeof current);
      continue;
    }
    for (unsigned i = 0; i < current.count; ++i) {
      const char *spec = current.items[i];
      pmpkg_t *match = alpm_find_satisfier(cache, spec);
      if (pm_errno) return -1;
      if (match == target) {
        fprintf(stderr, "error: %s requires %s\n", installed->name, spec);
        return fail(PM_ERR_UNSATISFIED_DEPS);
      }
    }
  }
  if (adding) {
    for (unsigned i = 0; i < payload.deps.count; ++i) {
      const char *spec = payload.deps.items[i];
      pmpkg_t *match = alpm_find_satisfier(cache, spec);
      if (pm_errno) return -1;
      if (!match) {
        fprintf(stderr, "error: %s requires %s\n", target->name, spec);
        return fail(PM_ERR_UNSATISFIED_DEPS);
      }
    }
  }
  return 0;
}

int pm_prepare_local(pmtrans_t *trans) {
  alpm_list_t *list = trans->add ? trans->add : trans->remove;
  if (!list || list->next || (trans->add && trans->remove)) return fail(PM_ERR_TRANS_TYPE);
  pmpkg_t *pkg = list->data;
  alpm_list_t *files = alpm_pkg_get_files(pkg);
  if (!files || pkg->backup || !pm_valid_name(pkg->name) || !pm_valid_version(pkg->version) ||
      strlen(pkg->name) >= sizeof payload.name || strlen(pkg->version) >= sizeof payload.version ||
      !strcmp(pkg->name, "pacman")) return fail(PM_ERR_PKG_INVALID);
  if (trans->remove) {
    strcpy(payload.name, pkg->name);
    strcpy(payload.version, pkg->version);
    payload.count = 0;
  }
  unsigned total = 0, i = 0;
  for (; files; files = files->next, ++i) {
    if (i >= PM_MAX_FILES) return fail(PM_ERR_PKG_INVALID);
    struct pm_entry *entry = &payload.entries[i];
    const char *file = files->data;
    if (!file || strncmp(file, "bin/", 4) || !pm_valid_name(file + 4) ||
        !strcmp(file, "bin/pacman") || strlen(file) >= sizeof entry->file ||
        (i && strcmp(payload.entries[i-1].file, file) >= 0)) return fail(PM_ERR_FILE_CONFLICTS);
    if ((unsigned)snprintf(targets[i], PATH_MAX, "%s%s", alpm_option_get_root(), file)
        >= PATH_MAX) return fail(PM_ERR_PKG_INVALID_NAME);
    struct stat st;
    if (trans->add) {
      if (i >= payload.count || strcmp(file, entry->file)) return fail(PM_ERR_PKG_INVALID);
      if (!lstat(targets[i], &st) || errno != ENOENT) return fail(PM_ERR_FILE_CONFLICTS);
    } else {
      strcpy(entry->file, file);
      if (lstat(targets[i], &st) || read_installed(i, &st, total))
        return fail(PM_ERR_PKG_CANT_REMOVE);
      total += entry->size;
      ++payload.count;
    }
  }
  if (i != payload.count) return fail(PM_ERR_PKG_INVALID);
  if (shared_file(pkg)) return fail(PM_ERR_FILE_CONFLICTS);
  return check_dependencies(pkg, trans->add != NULL);
}

// Verify from the same exclusive descriptor before publishing the metadata.
static int matches(int fd, const unsigned char *data, unsigned left) {
  unsigned char buf[512];
  if (lseek(fd, 0, SEEK_SET)) return 0;
  while (left) {
    unsigned size = left < sizeof buf ? left : sizeof buf;
    int n = read(fd, buf, size);
    if (n <= 0 || memcmp(buf, data, (unsigned)n)) return 0;
    data += n;
    left -= (unsigned)n;
  }
  return read(fd, buf, 1) == 0;
}

static int create_file(unsigned i) {
  const struct pm_entry *entry = &payload.entries[i];
  const unsigned char *data = payload.data + entry->offset;
  int fd = open(targets[i], O_CREAT | O_RDWR | O_EXCL, entry->mode);
  if (fd < 0) {
    if (errno == ENOSPC) return fail(PM_ERR_DISK_SPACE);
    return fail(errno == EEXIST ? PM_ERR_FILE_CONFLICTS : PM_ERR_WRITE);
  }
  unsigned n = 0;
  while (n < entry->size) {
    int count = write(fd, data + n, entry->size - n);
    if (count <= 0) break;
    n += count;
  }
  int full = n != entry->size && errno == ENOSPC;
  struct stat st;
  int invalid = n != entry->size || fstat(fd, &st) ||
                (st.st_mode & 07777) != entry->mode || st.st_size != entry->size ||
                !matches(fd, data, entry->size);
  if (!close(fd) && !invalid) return 0;
  if (unlink(targets[i])) return fail(PM_ERR_TRANS_ABORT);
  return fail(full ? PM_ERR_DISK_SPACE : PM_ERR_WRITE);
}

static int install_files(pmdb_t *db, pmpkg_t *pkg) {
  unsigned created = 0;
  while (created < payload.count && !create_file(created)) ++created;
  if (created == payload.count) {
    int result = pm_db_write(db, pkg);
    if (!result) return 0;
    pm_errno = result == PM_DB_INCOMPLETE ? PM_ERR_TRANS_ABORT : PM_ERR_DB_WRITE;
  }
  while (created) {
    if (unlink(targets[--created])) pm_errno = PM_ERR_TRANS_ABORT;
  }
  return -1;
}

static int remove_files(pmdb_t *db, pmpkg_t *pkg) {
  // Compare both exact records to the entire fresh snapshot before unlink.
  int result = pm_db_remove(db, pkg);
  if (result) return fail(result == PM_DB_INCOMPLETE ? PM_ERR_TRANS_ABORT : PM_ERR_DB_REMOVE);
  for (unsigned i = 0; i < payload.count; ++i) {
    if (!unlink(targets[i])) continue;
    int lost = 0;
    while (i) {
      if (create_file(--i)) lost = 1;
    }
    if (pm_db_write(db, pkg)) lost = 1;
    return fail(lost ? PM_ERR_TRANS_ABORT : PM_ERR_PKG_CANT_REMOVE);
  }
  return 0;
}

int pm_commit_local(pmtrans_t *trans) {
  pmdb_t *db = alpm_option_get_localdb();
  pmpkg_t *pkg = (trans->add ? trans->add : trans->remove)->data;
  if (trans->add ? install_files(db, pkg) : remove_files(db, pkg)) return -1;

  printf("%s %s %s\n", trans->add ? "installed" : "removed", pkg->name, pkg->version);
  return 0;
}
