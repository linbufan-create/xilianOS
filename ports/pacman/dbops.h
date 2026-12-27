// SPDX-License-Identifier: GPL-3.0-only
#pragma once
#include <alpm.h>

// The transaction supplies these from the archive at install time and from
// a fresh read of the payload at removal time. This is a change detector,
// not a signature. Only use trusted, local single-file packages.
unsigned pm_payload_size(void);
unsigned pm_payload_mode(void);
unsigned pm_payload_sum(void);

enum { PM_DB_INCOMPLETE = -2 };
int pm_db_write(pmdb_t *db, pmpkg_t *pkg);
int pm_db_remove(pmdb_t *db, pmpkg_t *pkg);

#ifdef XOS_LOCAL_DB_IMPL
// Included at the end of the ported libalpm/be_local.c translation unit.
#include "archive_port.h"
#include "../../libc/internal.h"
#include <fcntl.h>

static int pm_db_parents(const char *base) {
  // XilianOS RAMFS has no symlinks. Reject redirected directories when
  // exercising the same executable in a private Linux test tree, too.
  if (!base || (strncmp(base, "/ram/", 5) && strncmp(base, "/tmp/", 5))) return -1;
  char path[PATH_MAX];
  unsigned len = strlen(base);
  if (len >= sizeof path || base[len-1] != '/') return -1;
  strcpy(path, base);
  for (char *start = path + 1, *end; (end = strchr(start, '/')); start = end+1) {
    struct stat st;
    *end = 0;
    if (!*start || !strcmp(start, ".") || !strcmp(start, "..") ||
        lstat(path, &st) || !S_ISDIR(st.st_mode)) return -1;
    *end = '/';
  }
  return 0;
}

static char *pm_db_path(pmdb_t *db, pmpkg_t *info) {
  if (!db || !db->is_local || strcmp(db->treename, "local") ||
      !info || !info->name || !info->version || !info->files ||
      info->files->next || info->backup || !info->files->data) return NULL;
  const char *file = info->files->data;
  if (strlen(info->name) >= 24 || strlen(info->version) >= 24 ||
      strlen(file) >= 32 || strncmp(file, "bin/", 4) ||
      !pm_valid_name(info->name) || !pm_valid_version(info->version) ||
      !pm_valid_name(file+4) ||
      (pm_payload_mode() != 0755 && pm_payload_mode() != 0644) ||
      pm_payload_size() > 65536 || pm_db_parents(_alpm_db_path(db))) return NULL;
  char *path = get_pkgpath(db, info);
  if (path && strlen(path) + sizeof "files" > PATH_MAX) {
    free(path);
    return NULL;
  }
  return path;
}

// Reserve the stream first, then atomically create a new name. fopen("w")
// alone would truncate an existing record on a conflicting creation.
static FILE *pm_db_create(const char *path) {
  FILE *fp = calloc(1, sizeof *fp);
  if (!fp) return NULL;
  fp->fd = open(path, O_WRONLY | O_CREAT | O_EXCL, 0644);
  if (fp->fd < 0) {
    free(fp);
    return NULL;
  }
  return fp;
}

static int pm_db_finish(FILE *fp) {
  int failed = ferror(fp);
  return fclose(fp) || failed ? -1 : 0;
}

static int pm_db_contents(const char *path, const char *expected) {
  struct stat st;
  char bytes[192];
  unsigned n = strlen(expected);
  if (n >= sizeof bytes || lstat(path, &st) || !S_ISREG(st.st_mode) ||
      st.st_nlink != 1 || st.st_size != n) return -1;
  int fd = open(path, O_RDONLY);
  if (fd < 0) return -1;
  int ok = read(fd, bytes, sizeof bytes) == (int)n && !memcmp(bytes, expected, n);
  return close(fd) || !ok ? -1 : 0;
}

static int pm_db_entries(char *pkgpath) {
  // lstat of a trailing slash would follow a link to a directory.
  struct stat st;
  unsigned last = strlen(pkgpath)-1;
  pkgpath[last] = 0;
  int ok = !lstat(pkgpath, &st) && S_ISDIR(st.st_mode);
  pkgpath[last] = '/';
  if (!ok) return -1;
  DIR *dir = opendir(pkgpath);
  if (!dir) return -1;
  unsigned seen = 0;
  for (;;) {
    errno = 0;
    struct dirent *entry = readdir(dir);
    if (!entry) {
      ok = !errno;
      break;
    }
    const char *name = entry->d_name;
    if (!strcmp(name, ".") || !strcmp(name, "..")) continue;
    if (!strcmp(name, "desc")) seen |= 1;
    else if (!strcmp(name, "files")) seen |= 2;
    else {
      ok = 0;
      break;
    }
  }
  return closedir(dir) || !ok || seen != 3 ? -1 : 0;
}

static int pm_db_restore(const char *path, const char *text) {
  FILE *fp = pm_db_create(path);
  if (!fp) return PM_DB_INCOMPLETE;
  fputs(text, fp);
  if (pm_db_finish(fp)) {
    unlink(path);
    return PM_DB_INCOMPLETE;
  }
  return pm_db_contents(path, text) ? PM_DB_INCOMPLETE : 0;
}

// Preflight the whole record, including the payload fingerprint, before
// either unlink. No recursive deletion and no untrusted filenames as paths.
static int pm_db_checked(char *pkgpath, pmpkg_t *info, int remove) {
  char desc[PATH_MAX], files[PATH_MAX], metadata[192], list[64];
  if (pm_db_entries(pkgpath)) return -1;
  snprintf(desc, sizeof desc, "%sdesc", pkgpath);
  snprintf(files, sizeof files, "%sfiles", pkgpath);
  if ((unsigned)snprintf(metadata, sizeof metadata,
      "%%NAME%%\n%s\n\n%%VERSION%%\n%s\n\n%%XOSFILE%%\n%u %u %u\n\n",
      info->name, info->version, pm_payload_size(), pm_payload_mode(),
      pm_payload_sum()) >= sizeof metadata ||
      (unsigned)snprintf(list, sizeof list, "%%FILES%%\n%s\n\n",
      (char *)info->files->data) >= sizeof list ||
      pm_db_contents(desc, metadata) || pm_db_contents(files, list)) return -1;
  if (!remove) return 0;
  if (unlink(files)) return -1;
  if (unlink(desc)) {
    return pm_db_restore(files, list) ? PM_DB_INCOMPLETE : -1;
  }
  if (rmdir(pkgpath)) {
    // In particular, the shell can have the package directory as its cwd.
    int lost = pm_db_restore(desc, metadata);
    if (pm_db_restore(files, list)) lost = PM_DB_INCOMPLETE;
    return lost ? PM_DB_INCOMPLETE : -1;
  }
  return 0;
}
#endif
