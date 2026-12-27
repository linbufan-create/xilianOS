// SPDX-License-Identifier: GPL-3.0-only
#pragma once
#include <alpm.h>
#include "archive_port.h"

// The transaction supplies the archive at install time and a fresh read of
// each file at removal time. Its checksum detects changes, not authenticity.
const struct pm_archive *pm_payload(void);
unsigned pm_payload_sum(unsigned index);

enum { PM_DB_INCOMPLETE = -2 };
int pm_db_write(pmdb_t *db, pmpkg_t *pkg);
int pm_db_remove(pmdb_t *db, pmpkg_t *pkg);

#ifdef XOS_LOCAL_DB_IMPL
// Included at the end of the ported libalpm/be_local.c translation unit.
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

// Worst case: 23-byte package name and version, plus eight records of
// 5 size digits, 3 mode digits, 10 checksum digits and a 31-byte path.
struct pm_db_records {
  char desc[128 + 64 * PM_MAX_FILES], files[16 + 32 * PM_MAX_FILES];
  unsigned marker;
};

// Compute the expected bytes once, including each file's change detector.
// The upstream writers produce NAME, VERSION and FILES independently.
static int pm_db_format(pmpkg_t *info, struct pm_db_records *r) {
  const struct pm_archive *a = pm_payload();
  if (!a || !a->count || a->count > PM_MAX_FILES) return -1;
  unsigned d = snprintf(r->desc, sizeof r->desc, "%%NAME%%\n%s\n\n%%VERSION%%\n%s\n\n",
                        info->name, info->version);
  if (d >= sizeof r->desc) return -1;
  r->marker = d;
  unsigned n = snprintf(r->desc + d, sizeof r->desc - d, "%s\n",
                        a->count == 1 ? "%XOSFILE%" : "%XOSFILES%");
  if (n >= sizeof r->desc - d) return -1;
  d += n;
  unsigned f = snprintf(r->files, sizeof r->files, "%%FILES%%\n");
  if (f >= sizeof r->files) return -1;
  alpm_list_t *node = info->files;
  unsigned total = 0;
  for (unsigned i = 0; i < a->count; ++i, node = node->next) {
    const struct pm_entry *e = a->entries + i;
    if (!node || !node->data) return -1;
    const char *file = node->data;
    size_t len = strlen(file);
    if (len >= sizeof e->file || memcmp(e->file, file, len + 1) ||
        strncmp(file, "bin/", 4) || !pm_valid_name(file+4) || !strcmp(file, "bin/pacman") ||
        (i && strcmp(a->entries[i-1].file, file) >= 0) ||
        (e->mode != 0644 && e->mode != 0755) || !e->size ||
        e->size > sizeof a->data - total || e->offset > sizeof a->data - e->size) return -1;
    // Archive order and lexical order can differ. Each checked slice must
    // be disjoint even if neighboring entries belong to different offsets.
    for (unsigned j = 0; j < i; ++j) {
      const struct pm_entry *other = a->entries + j;
      if (e->offset < other->offset + other->size &&
          other->offset < e->offset + e->size) return -1;
    }
    total += e->size;
    // Keep single-file records byte-compatible with the first transaction port.
    n = snprintf(r->desc + d, sizeof r->desc - d, "%u %u %u%s%s\n",
                 e->size, e->mode, pm_payload_sum(i),
                 a->count == 1 ? "" : " ", a->count == 1 ? "" : file);
    if (n >= sizeof r->desc - d) return -1;
    d += n;
    n = snprintf(r->files + f, sizeof r->files - f, "%s\n", file);
    if (n >= sizeof r->files - f) return -1;
    f += n;
  }
  if (node || d + 2 > sizeof r->desc || f + 2 > sizeof r->files) return -1;
  strcpy(r->desc + d, "\n");
  strcpy(r->files + f, "\n");
  return 0;
}

static char *pm_db_path(pmdb_t *db, pmpkg_t *info, struct pm_db_records *r) {
  if (!db || !db->is_local || strcmp(db->treename, "local") ||
      !info || !info->name || !info->version || info->backup ||
      strlen(info->name) >= 24 || strlen(info->version) >= 24 ||
      !pm_valid_name(info->name) || !pm_valid_version(info->version) ||
      pm_db_parents(_alpm_db_path(db)) || pm_db_format(info, r)) return NULL;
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
  char bytes[128];
  unsigned n = strlen(expected);
  if (lstat(path, &st) || !S_ISREG(st.st_mode) || st.st_nlink != 1 || st.st_size != n) return -1;
  int fd = open(path, O_RDONLY);
  if (fd < 0) return -1;
  unsigned done = 0;
  while (done < n) {
    int got = read(fd, bytes, sizeof bytes);
    if (got <= 0 || (unsigned)got > n - done || memcmp(bytes, expected + done, got)) break;
    done += got;
  }
  return close(fd) || done != n ? -1 : 0;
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
static int pm_db_checked(char *pkgpath, const struct pm_db_records *r, int remove) {
  char desc[PATH_MAX], files[PATH_MAX];
  if (pm_db_entries(pkgpath)) return -1;
  snprintf(desc, sizeof desc, "%sdesc", pkgpath);
  snprintf(files, sizeof files, "%sfiles", pkgpath);
  if (pm_db_contents(desc, r->desc) || pm_db_contents(files, r->files)) return -1;
  if (!remove) return 0;
  if (unlink(files)) return -1;
  if (unlink(desc)) {
    return pm_db_restore(files, r->files) ? PM_DB_INCOMPLETE : -1;
  }
  if (rmdir(pkgpath)) {
    // In particular, the shell can have the package directory as its cwd.
    int lost = pm_db_restore(desc, r->desc);
    if (pm_db_restore(files, r->files)) lost = PM_DB_INCOMPLETE;
    return lost ? PM_DB_INCOMPLETE : -1;
  }
  return 0;
}
#endif
