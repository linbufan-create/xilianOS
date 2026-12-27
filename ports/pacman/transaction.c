// SPDX-License-Identifier: GPL-3.0-only
// Local adapter for libalpm 3.5.4. Group fresh installs or replace one package.
// No external helper, package script, recursive delete or unchecked overwrite.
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

// Keep the complete previous version in BSS until the new records and
// files have both been read back. Each guest runs one transaction.
struct file_set {
  pmpkg_t *pkg;
  struct pm_archive payload;
  char targets[PM_MAX_FILES][PATH_MAX];
};
static struct file_set previous;
// These buffers live for one guest invocation. The loader retains archive
// bytes so a transaction never reopens its inputs after dependency checks.
static struct file_set *loaded[PM_REPO_LIMIT], *batch[PM_REPO_LIMIT];
static unsigned loaded_count, batch_count;

static struct file_set *find_set(const pmpkg_t *pkg) {
  for (unsigned i = 0; i < loaded_count; ++i)
    if (loaded[i]->pkg == pkg) return loaded[i];
  return NULL;
}

const struct pm_archive *pm_loaded_archive(const pmpkg_t *pkg) {
  const struct file_set *set = find_set(pkg);
  return set ? &set->payload : NULL;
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
  if (!full || loaded_count == PM_REPO_LIMIT) {
    pm_errno = PM_ERR_PKG_INVALID;
    return NULL;
  }
  struct file_set *set = malloc(sizeof *set);
  if (!set) { pm_errno = PM_ERR_MEMORY; return NULL; }
  if (pm_read_archive(filename, &set->payload) || !set->payload.count) {
    free(set);
    pm_errno = PM_ERR_PKG_INVALID;
    return NULL;
  }
  pmpkg_t *pkg = _alpm_pkg_new();
  if (!pkg) { free(set); return NULL; }
  pkg->ops = &default_pkg_ops;
  pkg->origin = PKG_FROM_FILE;
  pkg->infolevel = INFRQ_ALL;
  pkg->name = strdup(set->payload.name);
  pkg->version = strdup(set->payload.version);
  if (!pkg->name || !pkg->version) goto nomem;
  for (unsigned i = 0; i < set->payload.count; ++i) {
    const struct pm_entry *entry = &set->payload.entries[i];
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
  set->pkg = pkg;
  loaded[loaded_count++] = set;
  return pkg;
nomem:
  free(set);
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
int pm_canonical(const char *path) {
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
static int shared_file(const struct pm_archive *a) {
  pmdb_t *db = alpm_option_get_localdb();
  pm_errno = 0;
  for (alpm_list_t *it = alpm_db_get_pkgcache(db); it; it = it->next) {
    if (it->data == previous.pkg) continue;
    alpm_list_t *files = alpm_pkg_get_files(it->data);
    if (pm_errno) return 1;
    for (; files; files = files->next) {
      const char *other = files->data;
      if (!pm_canonical(other)) return 1;
      for (unsigned i = 0; i < a->count; ++i) {
        const char *file = a->entries[i].file;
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
      st->st_size > (int)(sizeof previous.payload.data - offset)) return -1;
  struct pm_entry *entry = &previous.payload.entries[i];
  entry->offset = offset;
  entry->size = (unsigned)st->st_size;
  entry->mode = st->st_mode & 07777;
  int fd = open(previous.targets[i], O_RDONLY);
  if (fd < 0) return -1;
  unsigned n = 0;
  while (n < entry->size) {
    int count = read(fd, previous.payload.data + offset + n, entry->size - n);
    if (count <= 0) break;
    n += count;
  }
  char extra;
  int ok = n == entry->size && read(fd, &extra, 1) == 0;
  return close(fd) || !ok ? -1 : 0;
}

// Only single-target removals are available. A new edge back to the
// upgraded package would leave the cycle impossible to remove. Walk the
// required packages once each, without recursion on the guest stack.
static int check_requirements(pmdb_t *db, alpm_list_t *cache) {
  const struct file_set *incoming = batch[0];
  if (!incoming->payload.deps.count) return 0;
  unsigned capacity = alpm_list_count(cache) + 1;
  pmpkg_t **queue = calloc(capacity, sizeof *queue);
  if (!queue) return fail(PM_ERR_MEMORY);
  unsigned count = 1;
  queue[0] = incoming->pkg;
  for (unsigned pos = 0; pos < count; ++pos) {
    struct pm_deps current;
    const struct pm_deps *deps = &incoming->payload.deps;
    if (pos) {
      if (pm_db_read_deps(db, queue[pos], &current)) {
        free(queue);
        return fail(PM_ERR_DB_OPEN);
      }
      deps = &current;
    }
    for (unsigned i = 0; i < deps->count; ++i) {
      const char *spec = deps->items[i];
      pmpkg_t *match = alpm_find_satisfier(cache, spec);
      if (pm_errno) { free(queue); return -1; }
      if (!match || match == previous.pkg) {
        if (match) fprintf(stderr, "error: dependency cycle through %s\n", match->name);
        else fprintf(stderr, "error: %s requires %s\n", queue[pos]->name, spec);
        free(queue);
        return fail(PM_ERR_UNSATISFIED_DEPS);
      }
      // A fresh install cannot be required by the previously valid tree.
      if (!previous.pkg) continue;
      unsigned j = 1;
      while (j < count && queue[j] != match) ++j;
      if (j == count) queue[count++] = match;
    }
  }
  free(queue);
  return 0;
}

// Check both directions. During an upgrade the previous package is about
// to leave the cache. Only the incoming version can replace it as provider.
static int check_dependencies(alpm_list_t *add) {
  pmdb_t *db = alpm_option_get_localdb();
  pm_errno = 0;
  alpm_list_t *cache = alpm_db_get_pkgcache(db);
  if (pm_errno) return -1;
  for (alpm_list_t *it = cache; it; it = it->next) {
    pmpkg_t *installed = it->data;
    struct pm_deps current;
    if (installed == previous.pkg) {
      if (pm_db_read_deps(db, installed, &previous.payload.deps)) return fail(PM_ERR_DB_OPEN);
      continue;
    }
    if (pm_db_read_deps(db, installed, &current)) return fail(PM_ERR_DB_OPEN);
    if (!previous.pkg) continue;
    for (unsigned i = 0; i < current.count; ++i) {
      const char *spec = current.items[i];
      pmpkg_t *match = alpm_find_satisfier(cache, spec);
      if (pm_errno) return -1;
      if (match != previous.pkg) continue;
      if (add) {
        match = alpm_find_satisfier(add, spec);
        if (pm_errno) return -1;
        if (match) continue;
      }
      fprintf(stderr, "error: %s requires %s\n", installed->name, spec);
      return fail(PM_ERR_UNSATISFIED_DEPS);
    }
  }
  return add ? check_requirements(db, cache) : 0;
}

static int owned_before(const char *path) {
  if (!previous.pkg) return 0;
  for (unsigned i = 0; i < previous.payload.count; ++i)
    if (!strcmp(path, previous.payload.entries[i].file)) return 1;
  return 0;
}

static int prepare_files(struct file_set *set) {
  pmpkg_t *pkg = set->pkg;
  struct pm_archive *a = &set->payload;
  alpm_list_t *files = alpm_pkg_get_files(pkg);
  if (!files || pkg->backup || !pm_valid_name(pkg->name) || !pm_valid_version(pkg->version) ||
      strlen(pkg->name) >= sizeof a->name || strlen(pkg->version) >= sizeof a->version ||
      !strcmp(pkg->name, "pacman")) return fail(PM_ERR_PKG_INVALID);
  if (set == &previous) {
    strcpy(a->name, pkg->name);
    strcpy(a->version, pkg->version);
    a->count = 0;
  }
  unsigned total = 0, i = 0;
  for (; files; files = files->next, ++i) {
    if (i >= PM_MAX_FILES) return fail(PM_ERR_PKG_INVALID);
    struct pm_entry *entry = &a->entries[i];
    const char *file = files->data;
    if (!file || strncmp(file, "bin/", 4) || !pm_valid_name(file + 4) ||
        !strcmp(file, "bin/pacman") || strlen(file) >= sizeof entry->file ||
        (i && strcmp(a->entries[i-1].file, file) >= 0)) return fail(PM_ERR_FILE_CONFLICTS);
    char *path = set->targets[i];
    if ((unsigned)snprintf(path, PATH_MAX, "%s%s", alpm_option_get_root(), file)
        >= PATH_MAX) return fail(PM_ERR_PKG_INVALID_NAME);
    struct stat st;
    if (set != &previous) {
      if (i >= a->count || strcmp(file, entry->file)) return fail(PM_ERR_PKG_INVALID);
      if (!owned_before(file) && (!lstat(path, &st) || errno != ENOENT))
        return fail(PM_ERR_FILE_CONFLICTS);
    } else {
      strcpy(entry->file, file);
      if (lstat(path, &st) || read_installed(i, &st, total)) return fail(PM_ERR_PKG_CANT_REMOVE);
      total += entry->size;
      ++a->count;
    }
  }
  if (i != a->count) return fail(PM_ERR_PKG_INVALID);
  return shared_file(a) ? fail(PM_ERR_FILE_CONFLICTS) : 0;
}

int pm_prepare_local(pmtrans_t *trans) {
  alpm_list_t *list = trans->add ? trans->add : trans->remove;
  if (!list || (trans->remove && (list->next || trans->add))) return fail(PM_ERR_TRANS_TYPE);
  pmdb_t *db = alpm_option_get_localdb();
  pm_errno = 0;
  previous.pkg = trans->remove ? list->data : alpm_db_get_pkg(db, alpm_pkg_get_name(list->data));
  if (pm_errno) return -1;
  if (previous.pkg && list->next) return fail(PM_ERR_TRANS_TYPE);
  if (previous.pkg && prepare_files(&previous)) return -1;

  // Only the offline resolver can submit multiple targets. It checks every
  // dependency against the installed cache or an earlier member. Validate
  // the local records and all paths before creating the first file.
  batch_count = 0;
  for (alpm_list_t *it = trans->add; it; it = it->next) {
    struct file_set *set = find_set(it->data);
    if (!set || batch_count == PM_REPO_LIMIT) return fail(PM_ERR_PKG_INVALID);
    if (list->next && alpm_db_get_pkg(db, set->pkg->name)) return fail(PM_ERR_TRANS_DUP_TARGET);
    if (pm_errno || prepare_files(set)) return -1;
    for (unsigned i = 0; i < batch_count; ++i)
      for (unsigned j = 0; j < batch[i]->payload.count; ++j)
        for (unsigned k = 0; k < set->payload.count; ++k)
          if (!strcmp(batch[i]->targets[j], set->targets[k])) return fail(PM_ERR_FILE_CONFLICTS);
    batch[batch_count++] = set;
  }
  return check_dependencies(batch_count == 1 ? trans->add : NULL);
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

static int create_file(const struct file_set *set, unsigned i) {
  const struct pm_entry *entry = &set->payload.entries[i];
  const unsigned char *data = set->payload.data + entry->offset;
  int fd = open(set->targets[i], O_CREAT | O_RDWR | O_EXCL, entry->mode);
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
  if (unlink(set->targets[i])) return fail(PM_ERR_TRANS_ABORT);
  return fail(full ? PM_ERR_DISK_SPACE : PM_ERR_WRITE);
}

static int install_files(pmdb_t *db, const struct file_set *set) {
  unsigned created = 0;
  while (created < set->payload.count && !create_file(set, created)) ++created;
  if (created == set->payload.count) {
    int result = pm_db_write(db, set->pkg, &set->payload);
    if (!result) return 0;
    pm_errno = result == PM_DB_INCOMPLETE ? PM_ERR_TRANS_ABORT : PM_ERR_DB_WRITE;
  }
  while (created) {
    if (unlink(set->targets[--created])) pm_errno = PM_ERR_TRANS_ABORT;
  }
  return -1;
}

// Restore every removed member even if another one cannot be recreated.
// Exclusive creates protect any unexpected file that appeared meanwhile.
static int restore_previous(pmdb_t *db, unsigned count, enum _pmerrno_t cause) {
  while (count) {
    if (create_file(&previous, --count)) cause = PM_ERR_TRANS_ABORT;
  }
  if (pm_db_write(db, previous.pkg, &previous.payload)) cause = PM_ERR_TRANS_ABORT;
  return fail(cause);
}

static int remove_files(pmdb_t *db) {
  // Compare both exact records to the entire fresh snapshot before unlink.
  int result = pm_db_remove(db, previous.pkg, &previous.payload);
  if (result) return fail(result == PM_DB_INCOMPLETE ? PM_ERR_TRANS_ABORT : PM_ERR_DB_REMOVE);
  for (unsigned i = 0; i < previous.payload.count; ++i) {
    if (unlink(previous.targets[i])) return restore_previous(db, i, PM_ERR_PKG_CANT_REMOVE);
  }
  return 0;
}

// A restrictive Linux umask or default ACL can turn every 0755 create
// into a mode mismatch, even during rollback. Probe the actual directory
// before removing anything. The reserved dot name cannot be a member.
static int check_restore_mode(void) {
  char path[PATH_MAX];
  if ((unsigned)snprintf(path, sizeof path, "%sbin/.pm-mode", alpm_option_get_root())
      >= sizeof path) return fail(PM_ERR_PKG_INVALID_NAME);
  int fd = open(path, O_RDWR | O_CREAT | O_EXCL, 0755);
  if (fd < 0) return fail(errno == ENOSPC ? PM_ERR_DISK_SPACE : PM_ERR_WRITE);
  struct stat st;
  int bad = fstat(fd, &st) || (st.st_mode & 07777) != 0755;
  if (close(fd)) bad = 1;
  if (unlink(path)) return fail(PM_ERR_TRANS_ABORT);
  if (bad) {
    fprintf(stderr, "error: cannot preserve package file modes\n");
    return fail(PM_ERR_WRITE);
  }
  return 0;
}

// Earlier dependencies in this transaction are all fresh installations.
// Roll back in reverse order. Stop on an incomplete removal to avoid
// stripping a still-published dependent of its prerequisites.
static int rollback_batch(pmdb_t *db, unsigned count, enum _pmerrno_t cause) {
  while (count) {
    const struct file_set *set = batch[--count];
    if (pm_db_remove(db, set->pkg, &set->payload)) return fail(PM_ERR_TRANS_ABORT);
    for (unsigned i = 0; i < set->payload.count; ++i)
      if (unlink(set->targets[i])) return fail(PM_ERR_TRANS_ABORT);
  }
  return fail(cause);
}

int pm_commit_local(pmtrans_t *trans) {
  pmdb_t *db = alpm_option_get_localdb();
  if (previous.pkg && (check_restore_mode() || remove_files(db))) return -1;
  if (trans->remove) {
    printf("removed %s %s\n", previous.pkg->name, previous.pkg->version);
    return 0;
  }
  for (unsigned i = 0; i < batch_count; ++i) {
    if (!install_files(db, batch[i])) continue;
    if (previous.pkg) return restore_previous(db, previous.payload.count, pm_errno);
    return rollback_batch(db, i, pm_errno);
  }
  // Never announce a partial install that could still be rolled back.
  for (unsigned i = 0; i < batch_count; ++i) {
    const pmpkg_t *pkg = batch[i]->pkg;
    printf("%s %s %s\n", previous.pkg ? "upgraded" : "installed", pkg->name, pkg->version);
  }
  return 0;
}
