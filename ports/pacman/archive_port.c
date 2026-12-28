// SPDX-License-Identifier: GPL-3.0-only
// Trusted POSIX ustar, optionally in one gzip member. Validate the complete stream before
// returning in-memory payloads. A tar checksum covers headers, not data.
#include "archive_port.h"
#include <fcntl.h>
#include <stdlib.h>
#include <tinf.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>

enum { BLOCK = 512, MAX_METADATA = 2048, MAX_ARCHIVE = 128 * 1024 };
struct header {
  char name[100], mode[8], uid[8], gid[8], size[12], mtime[12], sum[8];
  char type, link[100], format[8], user[32], group[32], device[16], prefix[155], pad[12];
};
_Static_assert(sizeof(struct header) == BLOCK, "POSIX ustar record");

static int alphanumeric(char c) {
  return (c >= '0' && c <= '9') || (c >= 'A' && c <= 'Z') || (c >= 'a' && c <= 'z');
}

int pm_valid_name(const char *s) {
  if (!alphanumeric(*s)) return 0;
  for (++s; *s; ++s)
    if (!alphanumeric(*s) && !strchr("_.+-", *s)) return 0;
  return 1;
}

static int valid_version(const char *s, int require_release) {
  if (!alphanumeric(*s)) return 0;
  while (*s && *s != '-') {
    if (!alphanumeric(*s) && !strchr("_.+", *s)) return 0;
    ++s;
  }
  if (!*s) return !require_release;
  if (!s[1]) return 0;
  for (++s; *s; ++s)
    if (*s < '0' || *s > '9') return 0;
  return 1;
}

int pm_valid_version(const char *s) {
  return valid_version(s, 1);
}

// Match the entire name, never a prefix such as "core" in "core-utils".
int pm_depends_on_self(const struct pm_deps *deps, const char *name) {
  size_t n = strlen(name);
  if (n >= PM_DEP_LEN) return 0;
  for (unsigned i = 0; i < deps->count; ++i) {
    const char *spec = deps->items[i];
    if (!strncmp(spec, name, n) && (!spec[n] || strchr("<>=", spec[n]))) return 1;
  }
  return 0;
}

int pm_add_dep(struct pm_deps *deps, const char *spec) {
  if (!deps || !spec || deps->count >= PM_MAX_DEPS || strlen(spec) >= PM_DEP_LEN) return -1;
  char name[24];
  unsigned n = 0;
  while (spec[n] && !strchr("<>=", spec[n])) {
    if (n == sizeof name - 1) return -1;
    name[n] = spec[n];
    ++n;
  }
  name[n] = 0;
  if (!pm_valid_name(name) || pm_depends_on_self(deps, name)) return -1;
  // Direct package dependencies only. No soname or versioned soname lookup.
  for (const char *p = name; *p; ++p) {
    if (!strncmp(p, ".so", 3) && (!p[3] || p[3] == '.')) return -1;
  }
  if (spec[n]) {
    const char *version = spec + n + 1;
    if (spec[n] != '=' && *version == '=') ++version;
    if (strlen(version) > 23 || !valid_version(version, 0)) return -1;
  }
  strcpy(deps->items[deps->count], spec);
  ++deps->count;
  return 0;
}

static char *trim(char *s) {
  while (*s == ' ' || *s == '\t') ++s;
  char *end = s + strlen(s);
  while (end > s && (end[-1] == ' ' || end[-1] == '\t')) *--end = 0;
  return s;
}

// Both search terms and displayed descriptions must fit one plain text field.
int pm_valid_text(const char *s) {
  if (!s || !*s || strlen(s) >= PM_DESCRIPTION_LEN) return 0;
  for (; *s; ++s)
    if ((unsigned char)*s < 32 || (unsigned char)*s > 126) return 0;
  return 1;
}

static int metadata(char *text, unsigned size, struct pm_archive *out, unsigned *declared) {
  // Only ignore descriptive fields from makepkg 3.5.4. Reject optional
  // dependencies, conflicts, replacements, backups and unknown directives.
  static const char *const optional[] = {
    "pkgbase", "url", "builddate", "packager", "license", "makepkgopt", NULL
  };
  for (unsigned i = 0; i < size; ++i)
    if ((unsigned char)text[i] < 32 && text[i] != '\n' && text[i] != '\t') return -1;
  text[size] = 0;
  while (*text) {
    char *line = text;
    text = strchr(line, '\n');
    if (text) *text++ = 0;
    else text = line + strlen(line);
    line = trim(line);
    if (!*line || *line == '#') continue;
    char *value = strchr(line, '=');
    if (!value) return -1;
    *value++ = 0;
    char *key = trim(line);
    value = trim(value);
    if (!strcmp(key, "pkgname")) {
      if (*out->name || strlen(value) >= sizeof out->name || !pm_valid_name(value)) return -1;
      strcpy(out->name, value);
    } else if (!strcmp(key, "pkgver")) {
      if (*out->version || strlen(value) >= sizeof out->version || !pm_valid_version(value))
        return -1;
      strcpy(out->version, value);
    } else if (!strcmp(key, "arch")) {
      if (*out->arch || (strcmp(value, "i386") && strcmp(value, "any"))) return -1;
      strcpy(out->arch, value);
    } else if (!strcmp(key, "pkgdesc")) {
      if (*out->description || !pm_valid_text(value)) return -1;
      strcpy(out->description, value);
    } else if (!strcmp(key, "depend")) {
      if (pm_add_dep(&out->deps, value)) return -1;
    } else if (!strcmp(key, "size")) {
      // Zero denotes an absent field. A nonempty payload cannot declare zero.
      if (*declared) return -1;
      for (; *value; ++value) {
        if (*value < '0' || *value > '9') return -1;
        *declared = *declared * 10 + (*value - '0');
        if (*declared > sizeof out->data) return -1;
      }
      if (!*declared) return -1;
    } else {
      unsigned i = 0;
      while (optional[i] && strcmp(key, optional[i])) ++i;
      if (!optional[i]) return -1;
    }
  }
  // A depend line can precede pkgname in the same metadata record.
  if (!*out->name || !*out->version || !*out->arch ||
      pm_depends_on_self(&out->deps, out->name))
    return -1;
  return 0;
}

static int zeros(const void *data, unsigned size) {
  const unsigned char *p = data;
  while (size--) if (*p++) return 0;
  return 1;
}

static int octal(const char *p, unsigned len, unsigned *value) {
  const char *end = p + len;
  while (p < end && *p == ' ') ++p;
  if (p == end || *p < '0' || *p > '7') return -1;
  unsigned n = 0;
  while (p < end && *p >= '0' && *p <= '7') {
    if (n > (~0u >> 3)) return -1;
    n = n * 8 + (*p++ - '0');
  }
  if (p == end) return -1;
  for (; p < end; ++p) if (*p && *p != ' ') return -1;
  *value = n;
  return 0;
}

static int check(struct header *h, unsigned *size, unsigned *mode) {
  if (memcmp(h->format, "ustar\0" "00", 8) || !zeros(h->link, sizeof h->link) ||
      !zeros(h->prefix, sizeof h->prefix) || !zeros(h->pad, sizeof h->pad)) return -1;
  // Require one unambiguous, NUL-padded path. No prefix, link or extension headers.
  if (h->name[sizeof h->name - 1]) return -1;
  unsigned n = strlen(h->name);
  if (!zeros(h->name + n, sizeof h->name - n)) return -1;
  unsigned sum, actual = 0;
  if (octal(h->sum, sizeof h->sum, &sum) || octal(h->size, sizeof h->size, size) ||
      octal(h->mode, sizeof h->mode, mode)) return -1;
  memset(h->sum, ' ', sizeof h->sum);
  for (unsigned i = 0; i < BLOCK; ++i) actual += ((const unsigned char *)h)[i];
  return sum == actual ? 0 : -1;
}

static int exact(int fd, void *data, unsigned size) {
  unsigned char *p = data;
  while (size) {
    int n = read(fd, p, size);
    if (n <= 0) return -1;
    p += n;
    size -= n;
  }
  return 0;
}

static int add_file(struct pm_archive *out, unsigned *total, const char *name,
                    unsigned mode, const unsigned char *data, unsigned size) {
  if (out->count == PM_MAX_FILES || !size || size > sizeof out->data - *total ||
      (mode != 0755 && mode != 0644) || strlen(name) >= sizeof out->entries[0].file ||
      strncmp(name, "bin/", 4) || !pm_valid_name(name + 4) || !strcmp(name, "bin/pacman"))
    return -1;

  // Sort the small index as we go, leaving the larger file bytes in place.
  unsigned i = 0;
  while (i < out->count && strcmp(out->entries[i].file, name) < 0) ++i;
  struct pm_entry *entry = &out->entries[i];
  if (i < out->count) {
    if (!strcmp(entry->file, name)) return -1;
    memmove(entry + 1, entry, (out->count - i) * sizeof *entry);
  }
  strcpy(entry->file, name);
  entry->size = size;
  entry->mode = mode;
  entry->offset = *total;
  memcpy(out->data + *total, data, size);
  *total += size;
  ++out->count;
  return 0;
}

static int unpack(const unsigned char *tar, unsigned left, struct pm_archive *out) {
  if (!left || left > MAX_ARCHIVE || (left & (BLOCK-1))) return -1;
  int directory = 0;
  unsigned total = 0, declared = 0;
  while (left >= BLOCK) {
    struct header h;
    memcpy(&h, tar, BLOCK);
    tar += BLOCK;
    left -= BLOCK;
    if (zeros(&h, BLOCK)) {
      // Require at least one more zero block and no trailing data.
      if (!left || !*out->name || !out->count || !zeros(tar, left)) return -1;
      if (declared && declared != total) return -1;
      out->size = total;
      return 0;
    }
    unsigned size, mode;
    if (check(&h, &size, &mode) || size > left) return -1;
    if (h.type == '5') {
      if (directory || size || strcmp(h.name, "bin/")) return -1;
      directory = 1;
      continue;
    }
    if (h.type && h.type != '0') return -1;
    if (!strcmp(h.name, ".PKGINFO")) {
      char text[MAX_METADATA + 1];
      if (*out->name || size > MAX_METADATA) return -1;
      memcpy(text, tar, size);
      if (metadata(text, size, out, &declared)) return -1;
    } else if (add_file(out, &total, h.name, mode, tar, size)) return -1;
    // left is a multiple of BLOCK, so size rounded up still fits.
    unsigned pad = (BLOCK - (size % BLOCK)) % BLOCK;
    if (!zeros(tar + size, pad)) return -1;
    tar += size + pad;
    left -= size + pad;
  }
  return -1;
}

static int decode(const unsigned char *raw, unsigned n, struct pm_archive *out) {
  if (n < 2 || raw[0] != 0x1f || raw[1] != 0x8b) return unpack(raw, n, out);
  if (n < 18) return -1;
  // ISIZE is untrusted. Use it only within the tar limit, and require tinf
  // to consume the member exactly and verify the produced length and CRC.
  const unsigned char *p = raw + n - 4;
  unsigned size = p[0] | ((unsigned)p[1]<<8) | ((unsigned)p[2]<<16) | ((unsigned)p[3]<<24);
  if (!size || size > MAX_ARCHIVE || size % BLOCK) return -1;
  unsigned char *tar = malloc(size);
  if (!tar) return -1;
  int rc = tinf_gzip_uncompress(tar, &size, raw, n);
  if (rc == TINF_OK) rc = unpack(tar, size, out);
  free(tar);
  return rc ? -1 : 0;
}

int pm_read_archive(const char *path, struct pm_archive *out) {
  if (!path || !out) return -1;
  out->name[0] = out->version[0] = 0;
  out->arch[0] = out->description[0] = 0;
  out->stored_size = out->size = out->count = out->deps.count = 0;
  struct stat st;
  if (lstat(path, &st) || !S_ISREG(st.st_mode)) return -1;
  int fd = open(path, O_RDONLY);
  if (fd < 0) return -1;
  int rc = -1;
  if (!fstat(fd, &st) && S_ISREG(st.st_mode) && st.st_size > 0 && st.st_size <= MAX_ARCHIVE) {
    unsigned n = (unsigned)st.st_size;
    out->stored_size = n;
    unsigned char *raw = malloc(n);
    unsigned char extra;
    if (raw && !exact(fd, raw, n) && !read(fd, &extra, 1)) rc = decode(raw, n, out);
    free(raw);
  }
  return close(fd) ? -1 : rc;
}
