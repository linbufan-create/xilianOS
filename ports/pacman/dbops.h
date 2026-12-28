// SPDX-License-Identifier: GPL-3.0-only
#pragma once
#include <alpm.h>
#include "archive_port.h"
#include "fingerprint.h"

enum { PM_DB_INCOMPLETE = -2 };

struct pm_checks {
  unsigned count;
  struct {
    unsigned size, mode, sum;
    const char *file;  // Borrowed from the local package's cached file list.
  } entries[PM_MAX_FILES];
};

// Includes 23-byte package and version fields, one newline per dependency,
// and room for 5 size digits, 3 mode digits, 10 checksum digits and a 31-byte path.
enum { PM_DESC_CAP = 144 + PM_DESCRIPTION_LEN + PM_MAX_DEPS * PM_DEP_LEN + 64 * PM_MAX_FILES };
int pm_db_reason_load(pmdb_t *db, pmpkg_t *info, char *original);
int pm_db_reason_save(pmdb_t *db, pmpkg_t *info, const char *original);
int pm_db_read_deps(pmdb_t *db, pmpkg_t *info, struct pm_deps *out);
int pm_db_read_metadata(pmdb_t *db, pmpkg_t *info, struct pm_deps *out,
                        char description[PM_DESCRIPTION_LEN]);
int pm_db_read_files(pmdb_t *db, pmpkg_t *info, alpm_list_t **out);
// 0: checked records, 1: valid records without fingerprints, -1: invalid.
int pm_db_read_checks(pmdb_t *db, pmpkg_t *info, struct pm_checks *out);
int pm_db_write(pmdb_t *db, pmpkg_t *pkg, const struct pm_archive *a);
int pm_db_verify(pmdb_t *db, pmpkg_t *pkg, const struct pm_archive *a);
int pm_db_remove(pmdb_t *db, pmpkg_t *pkg, const struct pm_archive *a);

#ifdef XOS_LOCAL_DB_IMPL
// Included at the end of the ported libalpm/be_local.c translation unit.
#include "../../libc/internal.h"
#include <fcntl.h>
#include "transaction.h"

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

struct pm_db_records {
  char desc[PM_DESC_CAP], files[16 + 32 * PM_MAX_FILES];
  unsigned marker;
};

static unsigned pm_db_header(char *buf, unsigned capacity, const pmpkg_t *pkg) {
  return snprintf(buf, capacity, "%%NAME%%\n%s\n\n%%VERSION%%\n%s\n\n",
                  pkg->name, pkg->version);
}

static int pm_db_member(const char *file) {
  return !strncmp(file, "bin/", 4) && pm_valid_name(file+4) && strcmp(file, "bin/pacman");
}

// Compute the expected bytes once, including each file's change detector.
// Upstream independently emits NAME, VERSION, REASON, DESC, DEPENDS and FILES.
static int pm_db_format(pmpkg_t *info, const struct pm_archive *a, struct pm_db_records *r) {
  if (!a || !a->count || a->count > PM_MAX_FILES ||
      strcmp(info->name, a->name) || strcmp(info->version, a->version)) return -1;
  unsigned d = pm_db_header(r->desc, sizeof r->desc, info);
  if (d >= sizeof r->desc || a->deps.count > PM_MAX_DEPS) return -1;
  if (info->reason == PM_PKG_REASON_DEPEND) {
    unsigned n = snprintf(r->desc + d, sizeof r->desc - d, "%%REASON%%\n1\n\n");
    if (n >= sizeof r->desc - d) return -1;
    d += n;
  } else if (info->reason != PM_PKG_REASON_EXPLICIT) return -1;
  // Keep REASON at its fixed insertion point for atomic -D updates.
  if (a->description[0]) {
    if (!pm_valid_text(a->description)) return -1;
    unsigned n = snprintf(r->desc + d, sizeof r->desc - d, "%%DESC%%\n%s\n\n", a->description);
    if (n >= sizeof r->desc - d) return -1;
    d += n;
  }
  if (a->deps.count) {
    struct pm_deps checked;
    checked.count = 0;
    unsigned n = snprintf(r->desc + d, sizeof r->desc - d, "%%DEPENDS%%\n");
    if (n >= sizeof r->desc - d) return -1;
    d += n;
    for (unsigned i = 0; i < a->deps.count; ++i) {
      const char *spec = a->deps.items[i];
      unsigned len = 0;
      while (len < PM_DEP_LEN && spec[len]) ++len;
      if (len == PM_DEP_LEN || pm_add_dep(&checked, spec)) return -1;
      n = snprintf(r->desc + d, sizeof r->desc - d, "%s\n", spec);
      if (n >= sizeof r->desc - d) return -1;
      d += n;
    }
    if (pm_depends_on_self(&checked, info->name) || d + 1 >= sizeof r->desc) return -1;
    r->desc[d++] = '\n';
  }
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
    if (len >= sizeof e->file || memcmp(e->file, file, len + 1) || !pm_db_member(file) ||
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
    unsigned sum = pm_checksum_update(PM_CHECKSUM_INIT, a->data + e->offset, e->size);
    // Keep single-file records byte-compatible with the first transaction port.
    n = snprintf(r->desc + d, sizeof r->desc - d, "%u %u %u%s%s\n",
                 e->size, e->mode, sum,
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

static char *pm_db_path(pmdb_t *db, pmpkg_t *info, const struct pm_archive *a,
                        struct pm_db_records *r) {
  if (!db || !db->is_local || !db->treename || strcmp(db->treename, "local") ||
      !info || !info->name || !info->version ||
      strlen(info->name) >= 24 || strlen(info->version) >= 24 ||
      !pm_valid_name(info->name) || !pm_valid_version(info->version) ||
      !_alpm_db_path(db) || (r && (info->backup || pm_db_format(info, a, r)))) return NULL;
  char *path = get_pkgpath(db, info);
  // A write may create the package directory, a dependency read requires
  // that directory to exist already. Neither may follow a parent symlink.
  if (path && (strlen(path) + sizeof "files" > PATH_MAX ||
               pm_db_parents(r ? _alpm_db_path(db) : path))) {
    free(path);
    return NULL;
  }
  return path;
}

// Consume a canonical unsigned decimal and exactly one separator.
static int pm_db_number(char **cursor, char sep, unsigned *out) {
  char *p = *cursor;
  if (*p < '0' || *p > '9' || (*p == '0' && p[1] != sep)) return -1;
  unsigned n = 0;
  do {
    unsigned digit = *p++ - '0';
    if (n > UINT32_MAX / 10 || (n == UINT32_MAX / 10 && digit > UINT32_MAX % 10)) return -1;
    n = n * 10 + digit;
  } while (*p >= '0' && *p <= '9');
  if (*p != sep) return -1;
  *out = n;
  *cursor = p + 1;
  return 0;
}

// Only the bootstrapper creates this exact pair. Do not extend the size
// limit or allow reserved paths in ordinary package transactions.
static int pm_db_boot(char *p, struct pm_checks *checks, alpm_list_t *files) {
  for (unsigned i = 0; i < 2; ++i) {
    unsigned size, mode, sum;
    if (pm_db_number(&p, ' ', &size) || pm_db_number(&p, ' ', &mode) ||
        pm_db_number(&p, ' ', &sum)) return -1;
    if (!i) {
      if (!size || size > PM_BOOT_SIZE_MAX || mode != 0755) return -1;
    } else if (size != sizeof PM_BOOT_CONFIG - 1 || mode != 0644) return -1;
    const char *name = i ? "pm.conf" : "bin/pacman";
    unsigned n = strlen(name);
    if (strncmp(p, name, n) || p[n] != '\n') return -1;
    p += n + 1;
    if (checks) {
      if (!files || strcmp(files->data, name)) return -1;
      checks->entries[i].file = files->data;
      checks->entries[i].size = size;
      checks->entries[i].mode = mode;
      checks->entries[i].sum = sum;
      files = files->next;
    }
  }
  if (files || strcmp(p, "\n")) return -1;
  if (checks) checks->count = 2;
  return 0;
}

// Reject unexpected fields even after a valid marker. A parser that stops
// early could miss a dependent and allow its provider to be removed.
static int pm_db_marker(char *p, struct pm_checks *checks, alpm_list_t *files) {
  if (!*p) return 0; // Minimal local record without a payload fingerprint.
  int multi = !strncmp(p, "%XOSFILES%\n", sizeof "%XOSFILES%\n" - 1);
  if (!multi && strncmp(p, "%XOSFILE%\n", sizeof "%XOSFILE%\n" - 1)) return -1;
  p += multi ? sizeof "%XOSFILES%\n" - 1 : sizeof "%XOSFILE%\n" - 1;
  const char *last = NULL;
  unsigned count = 0, total = 0;
  while (*p != '\n') {
    unsigned size, mode, sum;
    if (++count > PM_MAX_FILES || pm_db_number(&p, ' ', &size) ||
        pm_db_number(&p, ' ', &mode) || pm_db_number(&p, multi ? ' ' : '\n', &sum) ||
        !size || size > PM_MAX_PAYLOAD - total ||
        (mode != 0644 && mode != 0755)) return -1;
    total += size;
    if (multi) {
      char *end = strchr(p, '\n');
      if (!end || end - p >= 32) return -1;
      *end = 0;
      if (!pm_db_member(p) || (last && strcmp(last, p) >= 0)) return -1;
      last = p;
      p = end + 1;
    }
    if (checks) {
      // A single-file marker has no pathname. Only its sole FILES entry
      // can supply it. Multi-file markers must match each name in order.
      if (!files || (multi ? strcmp(last, files->data) : !pm_db_member(files->data))) return -1;
      checks->entries[count-1].file = files->data;
      checks->entries[count-1].size = size;
      checks->entries[count-1].mode = mode;
      checks->entries[count-1].sum = sum;
      files = files->next;
    }
    if (!multi) break;
  }
  if (count < (multi ? 2u : 1u) || strcmp(p, "\n") || files) return -1;
  if (checks) checks->count = count;
  return 0;
}

static int pm_db_parse_deps(char *p, pmpkg_t *info, struct pm_deps *out,
                            struct pm_checks *checks, alpm_list_t *files,
                            char *description) {
  if (description) *description = 0;
  char prefix[96];
  unsigned len = pm_db_header(prefix, sizeof prefix, info);
  if (len >= sizeof prefix || strncmp(p, prefix, len)) return -1;
  p += len;
  // Older records and the bootstrap have no REASON. Do not infer how
  // they were installed from today's reverse dependencies.
  info->reason = PM_PKG_REASON_EXPLICIT;
  // A boot record must immediately follow VERSION, with no dependencies.
  if (!strncmp(p, "%XOSBOOT%\n", sizeof "%XOSBOOT%\n" - 1)) {
    if (strcmp(info->name, "pacman") || strcmp(info->version, "3.5.4-1")) return -1;
    return pm_db_boot(p + sizeof "%XOSBOOT%\n" - 1, checks, files);
  }
  // Match exactly the form emitted by 3.5.4. A second, misplaced or
  // malformed field must reach the strict marker check and fail.
  static const char dependency[] = "%REASON%\n1\n\n";
  if (!strncmp(p, dependency, sizeof dependency - 1)) {
    p += sizeof dependency - 1;
    info->reason = PM_PKG_REASON_DEPEND;
  }
  // A description is exactly one printable line, even if its contents
  // look like a field tag. Never interpret it as dependency metadata.
  if (!strncmp(p, "%DESC%\n", sizeof "%DESC%\n" - 1)) {
    p += sizeof "%DESC%\n" - 1;
    char *end = strchr(p, '\n');
    if (!end || end[1] != '\n') return -1;
    *end = 0;
    if (!pm_valid_text(p)) return -1;
    if (description) strcpy(description, p);
    p = end + 2;
  }
  if (!strncmp(p, "%DEPENDS%\n", sizeof "%DEPENDS%\n" - 1)) {
    p += sizeof "%DEPENDS%\n" - 1;
    while (*p != '\n') {
      char *end = strchr(p, '\n');
      if (!end) return -1;
      *end = 0;
      if (pm_add_dep(out, p)) return -1;
      p = end + 1;
    }
    if (!out->count || pm_depends_on_self(out, info->name)) return -1;
    ++p;
  }
  return pm_db_marker(p, checks, files);
}

static int pm_db_read_desc(pmdb_t *db, pmpkg_t *info, struct pm_deps *out,
                           struct pm_checks *checks, alpm_list_t *files, char *original,
                           char *description) {
  if (!out) return -1;
  out->count = 0;
  char *dir = pm_db_path(db, info, NULL, NULL);
  if (!dir) return -1;
  char path[PATH_MAX], text[PM_DESC_CAP];
  unsigned len = snprintf(path, sizeof path, "%sdesc", dir);
  free(dir);
  struct stat st;
  if (len >= sizeof path || lstat(path, &st) || !S_ISREG(st.st_mode) ||
      st.st_nlink != 1 || st.st_size <= 0 || st.st_size >= (int)sizeof text) return -1;
  int fd = open(path, O_RDONLY);
  if (fd < 0) return -1;
  unsigned done = 0;
  while (done < sizeof text) {
    int n = read(fd, text + done, sizeof text - done);
    if (!n) break;
    if (n < 0) { close(fd); return -1; }
    done += n;
  }
  if (close(fd) || done != (unsigned)st.st_size) return -1;
  text[done] = 0;
  // Parsing splits fields in place. Preserve every original byte for -D.
  if (original) memcpy(original, text, done+1);
  if (strlen(text) != done || pm_db_parse_deps(text, info, out, checks, files, description)) {
    out->count = 0;
    return -1;
  }
  return 0;
}

int pm_db_read_deps(pmdb_t *db, pmpkg_t *info, struct pm_deps *out) {
  return pm_db_read_desc(db, info, out, NULL, NULL, NULL, NULL);
}

int pm_db_read_metadata(pmdb_t *db, pmpkg_t *info, struct pm_deps *out,
                        char description[PM_DESCRIPTION_LEN]) {
  return pm_db_read_desc(db, info, out, NULL, NULL, NULL, description);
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

// The upstream FILES reader trims whitespace and merges repeated sections.
// Require an exact, single record before relying on it for a positive owner.
int pm_db_read_files(pmdb_t *db, pmpkg_t *info, alpm_list_t **out) {
  char *dir = pm_db_path(db, info, NULL, NULL);
  if (!dir) return -1;
  char path[PATH_MAX], text[sizeof(((struct pm_db_records *)0)->files)];
  unsigned len = snprintf(path, sizeof path, "%sfiles", dir);
  free(dir);
  struct stat st;
  if (len >= sizeof path || lstat(path, &st) || !S_ISREG(st.st_mode) ||
      st.st_nlink != 1 || st.st_size <= 0 || st.st_size >= (int)sizeof text) return -1;
  pm_errno = 0;
  alpm_list_t *files = alpm_pkg_get_files(info);
  if (pm_errno || info->backup) return -1;
  strcpy(text, "%FILES%\n");
  unsigned pos = strlen(text), count = 0;
  for (alpm_list_t *p = files; p; p = p->next) {
    const char *name = p->data;
    if (++count > PM_MAX_FILES || !pm_valid_text(name) || strlen(name) > 31 ||
        strchr(name, '\\') || *name == '%') return -1;
    for (alpm_list_t *q = files; q != p; q = q->next)
      if (!strcmp(q->data, name)) return -1;
    unsigned n = snprintf(text + pos, sizeof text - pos, "%s\n", name);
    if (n >= sizeof text - pos) return -1;
    pos += n;
  }
  if (pos + 2 > sizeof text) return -1;
  strcpy(text + pos, "\n");
  if (pm_db_contents(path, text)) return -1;
  *out = files;
  return 0;
}

static int pm_db_snapshot(pmdb_t *db, pmpkg_t *info, struct pm_checks *out, char *original) {
  if (!out) return -1;
  out->count = 0;
  alpm_list_t *files;
  if (pm_db_read_files(db, info, &files)) return -1;
  // Bootstrap records may contain ordinary relative paths such as pm.conf.
  for (alpm_list_t *p = files; p; p = p->next)
    if (!pm_canonical(p->data)) return -1;
  struct pm_deps deps;
  if (pm_db_read_desc(db, info, &deps, out, files, original, NULL)) return -1;
  return out->count ? 0 : 1;
}

int pm_db_read_checks(pmdb_t *db, pmpkg_t *info, struct pm_checks *out) {
  return pm_db_snapshot(db, info, out, NULL);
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

// -D holds the upstream transaction lock throughout. Validate both records
// before the same-reason fast path, even for an explicit (absent) reason.
int pm_db_reason_load(pmdb_t *db, pmpkg_t *info, char *original) {
  struct pm_checks checks;
  char *dir = pm_db_path(db, info, NULL, NULL);
  if (!dir) return -1;
  int invalid = !strcmp(info->name, "pacman") || pm_db_entries(dir);
  free(dir);
  return invalid || pm_db_snapshot(db, info, &checks, original) ? -1 : 0;
}

// A change touches only the reason field. Never truncate or unlink desc.
// An older kernel can reject rename with ENOSYS without losing the original.
int pm_db_reason_save(pmdb_t *db, pmpkg_t *info, const char *original) {
  static const char marker[] = "%REASON%\n1\n\n";
  char next[PM_DESC_CAP], desc[PATH_MAX], stage[PATH_MAX];
  unsigned pos = pm_db_header(next, sizeof next, info);
  if (pos >= sizeof next || strncmp(next, original, pos)) return -1;
  const char *tail = original + pos;
  if (info->reason == PM_PKG_REASON_DEPEND) {
    if (pos + sizeof marker > sizeof next || !strncmp(tail, marker, sizeof marker-1)) return -1;
    memcpy(next+pos, marker, sizeof marker-1);
    pos += sizeof marker-1;
  } else {
    if (info->reason != PM_PKG_REASON_EXPLICIT || strncmp(tail, marker, sizeof marker-1)) return -1;
    tail += sizeof marker-1;
  }
  if (strlen(tail) >= sizeof next - pos) return -1;
  strcpy(next+pos, tail);

  char *dir = pm_db_path(db, info, NULL, NULL);
  if (!dir) return -1;
  unsigned n = snprintf(stage, sizeof stage, "%s.reason", dir);
  unsigned m = snprintf(desc, sizeof desc, "%sdesc", dir);
  free(dir);
  if (n >= sizeof stage || m >= sizeof desc) return -1;
  FILE *fp = pm_db_create(stage);
  if (!fp) return -1;
  fputs(next, fp);
  struct stat old, tmp;
  if (pm_db_finish(fp) || pm_db_contents(stage, next) || pm_db_contents(desc, original) ||
      lstat(desc, &old) || lstat(stage, &tmp) || old.st_mode != tmp.st_mode) {
    return unlink(stage) ? PM_DB_INCOMPLETE : -1;
  }
  if (!rename(stage, desc)) return 0;
  if (errno == ENOSYS) fprintf(stderr, "error: kernel lacks rename for database updates\n");
  return unlink(stage) ? PM_DB_INCOMPLETE : -1;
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

// Validate the same complete records as pm_db_remove, without unlinking.
int pm_db_verify(pmdb_t *db, pmpkg_t *pkg, const struct pm_archive *a) {
  struct pm_db_records records;
  char *path = pm_db_path(db, pkg, a, &records);
  if (!path) return -1;
  int result = pm_db_checked(path, &records, 0);
  free(path);
  return result;
}
#endif
