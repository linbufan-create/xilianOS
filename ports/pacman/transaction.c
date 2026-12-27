// SPDX-License-Identifier: GPL-3.0-only
// Local adapter for libalpm 3.5.4. One trusted, dependency-free archive per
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
static char target[PATH_MAX];

unsigned pm_payload_size(void) { return payload.size; }
unsigned pm_payload_mode(void) { return payload.mode; }
unsigned pm_payload_sum(void) {
  // A change detector only. No authenticity guarantees.
  unsigned sum = 2166136261u;
  for (unsigned i = 0; i < payload.size; ++i)
    sum = (sum ^ payload.data[i]) * 16777619u;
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
  if (!full || pm_read_archive(filename, &payload) || !payload.size) {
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
  pkg->isize = payload.size;
  char *file = strdup(payload.file);
  if (file) pkg->files = alpm_list_add(NULL, file);
  if (!pkg->name || !pkg->version || !pkg->files) {
    if (!pkg->files) free(file);
    _alpm_pkg_free(pkg);
    pm_errno = PM_ERR_MEMORY;
    return NULL;
  }
  pkg->name_hash = _alpm_hash_sdbm(pkg->name);
  return pkg;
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
static int shared_file(pmpkg_t *pkg, const char *file) {
  pmdb_t *db = alpm_option_get_localdb();
  pm_errno = 0;
  for (alpm_list_t *it = alpm_db_get_pkgcache(db); it; it = it->next) {
    if (it->data == pkg) continue;
    alpm_list_t *files = alpm_pkg_get_files(it->data);
    if (pm_errno) return 1;
    for (; files; files = files->next)
      if (!canonical(files->data) || !strcmp(files->data, file)) return 1;
  }
  return pm_errno != 0;
}

// Re-read bytes and permission bits independently for the removal guard.
static int read_installed(const struct stat *st) {
  if (!S_ISREG(st->st_mode) || st->st_nlink != 1 || st->st_size <= 0 ||
      st->st_size > (int)sizeof payload.data) return -1;
  payload.size = (unsigned)st->st_size;
  payload.mode = st->st_mode & 07777;
  int fd = open(target, O_RDONLY);
  if (fd < 0) return -1;
  unsigned n = 0;
  while (n < payload.size) {
    int count = read(fd, payload.data + n, payload.size - n);
    if (count <= 0) break;
    n += count;
  }
  char extra;
  int ok = n == payload.size && read(fd, &extra, 1) == 0;
  return close(fd) || !ok ? -1 : 0;
}

int pm_prepare_local(pmtrans_t *trans) {
  alpm_list_t *list = trans->add ? trans->add : trans->remove;
  if (!list || list->next || (trans->add && trans->remove)) return fail(PM_ERR_TRANS_TYPE);
  pmpkg_t *pkg = list->data;
  alpm_list_t *files = alpm_pkg_get_files(pkg);
  if (!files || files->next || !files->data || pkg->backup ||
      !pm_valid_name(pkg->name) || !pm_valid_version(pkg->version) ||
      !strcmp(pkg->name, "pacman")) return fail(PM_ERR_PKG_INVALID);
  const char *file = files->data;
  if (strncmp(file, "bin/", 4) || !pm_valid_name(file + 4) ||
      !strcmp(file, "bin/pacman") || strlen(file) >= sizeof payload.file ||
      shared_file(pkg, file)) return fail(PM_ERR_FILE_CONFLICTS);
  if ((unsigned)snprintf(target, sizeof target, "%s%s", alpm_option_get_root(), file)
      >= sizeof target) return fail(PM_ERR_PKG_INVALID_NAME);
  struct stat st;
  if (trans->add) {
    if (!lstat(target, &st) || errno != ENOENT) return fail(PM_ERR_FILE_CONFLICTS);
  } else if (lstat(target, &st) || read_installed(&st)) {
    return fail(PM_ERR_PKG_CANT_REMOVE);
  }
  return 0;
}

static int install_file(pmdb_t *db, pmpkg_t *pkg) {
  int fd = open(target, O_CREAT | O_WRONLY | O_EXCL, payload.mode);
  if (fd < 0) return fail(PM_ERR_FILE_CONFLICTS);
  unsigned n = 0;
  while (n < payload.size) {
    int count = write(fd, payload.data + n, payload.size - n);
    if (count <= 0) break;
    n += count;
  }
  struct stat st;
  int invalid = n != payload.size || fstat(fd, &st) ||
                (st.st_mode & 07777) != payload.mode || st.st_size != payload.size;
  int result = close(fd) || invalid ? -1 : pm_db_write(db, pkg);
  if (result) {
    if (unlink(target) || result == PM_DB_INCOMPLETE) return fail(PM_ERR_TRANS_ABORT);
    return fail(PM_ERR_DB_WRITE);
  }
  return 0;
}

int pm_commit_local(pmtrans_t *trans) {
  pmdb_t *db = alpm_option_get_localdb();
  pmpkg_t *pkg = (trans->add ? trans->add : trans->remove)->data;
  if (trans->add) {
    if (install_file(db, pkg)) return -1;
  } else {
    // Compare the exact DB records to the fresh read before deleting anything.
    int result = pm_db_remove(db, pkg);
    if (result) return fail(result == PM_DB_INCOMPLETE ? PM_ERR_TRANS_ABORT : PM_ERR_DB_REMOVE);
    if (unlink(target)) {
      if (pm_db_write(db, pkg)) return fail(PM_ERR_TRANS_ABORT);
      return fail(PM_ERR_PKG_CANT_REMOVE);
    }
  }
  printf("%s %s %s\n", trans->add ? "installed" : "removed", pkg->name, pkg->version);
  return 0;
}
