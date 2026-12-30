// SPDX-License-Identifier: GPL-3.0-only
// Native i386 one-program packager for trusted, precompiled AUR inputs.
// The host checks source digests before compilation. No recipe evaluation.
#include "files.h"
#include "../../../kernel/elf32.h"
#include "../../pacman/archive_port.h"

enum { BLOCK = 512, RECORD = 20 * BLOCK, MAX_INFO = 2048, MAX_LICENSES = 8 };
static char source[8192 + 1], metadata[MAX_INFO + 1], version[24];
static const char *name, *base, *ver, *rel, *desc, *licenses[MAX_LICENSES];
static unsigned nlicenses;
static unsigned char program[PM_MAX_PAYLOAD];
// First a private load arena for the existing kernel validator, then tar bytes.
static unsigned char scratch[256 * 1024];

static int alnum(char c) {
  return (c >= '0' && c <= '9') || (c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z');
}

static int token(const char *s, const char *punct) {
  if (!s || !alnum(*s)) return 0;
  for (++s; *s; ++s) if (!alnum(*s) && !strchr(punct, *s)) return 0;
  return 1;
}

static char *trim(char *s) {
  while (*s == ' ' || *s == '\t') ++s;
  char *end = s + strlen(s);
  while (end > s && (end[-1] == ' ' || end[-1] == '\t' || end[-1] == '\r')) --end;
  *end = 0;
  return s;
}

static int field(const char *key, const char *value) {
  const char **slot;
  if (!strcmp(key, "pkgbase")) slot = &base;
  else if (!strcmp(key, "pkgname")) slot = &name;
  else if (!strcmp(key, "pkgver")) slot = &ver;
  else if (!strcmp(key, "pkgrel")) slot = &rel;
  else if (!strcmp(key, "pkgdesc")) slot = &desc;
  else if (!strcmp(key, "license")) {
    if (nlicenses == MAX_LICENSES || strlen(value) > 96) return 0;
    licenses[nlicenses++] = value;
    return 1;
  } else if (!strcmp(key, "depends")) {
    return !strcmp(value, "glibc") || !strcmp(value, "gcc-libs");
  } else {
    return !strcmp(key, "arch") || !strcmp(key, "url") || !strcmp(key, "source")
        || !strcmp(key, "sha256sums") || !strcmp(key, "sha384sums") || !strcmp(key, "sha512sums");
  }
  if (*slot) return 0;
  *slot = value;
  return 1;
}

static int parse(int size) {
  if (size <= 0) return 0;
  for (int i = 0; i < size; ++i) if (!source[i]) return 0;
  source[size] = 0;
  char *next;
  for (char *line = source; line; line = next) {
    next = strchr(line, '\n');
    if (next) *next++ = 0;
    line = trim(line);
    if (!*line || *line == '#') continue;
    char *eq = strchr(line, '=');
    if (!eq) return 0;
    *eq++ = 0;
    char *value = trim(eq);
    for (char *p = value; *p; ++p) if (*p < 32 || *p > 126) return 0;
    if (!*value || !field(trim(line), value)) return 0;
  }
  if (!base || !token(name, "_.+-") || strlen(name) > 23 || strcmp(name, base)
      || !strcmp(name, "pacman") || !token(ver, "_.+") || !rel
      || !desc || strlen(desc) >= PM_DESCRIPTION_LEN || !nlicenses) return 0;
  for (const char *p = rel; *p; ++p) if (*p < '0' || *p > '9') return 0;
  int n = snprintf(version, sizeof version, "%s-%s", ver, rel);
  return n > 0 && n < (int)sizeof version;
}

static int pkginfo(unsigned bytes) {
  int n = snprintf(metadata, sizeof metadata,
                   "pkgname = %s\npkgver = %s\narch = i386\nsize = %u\npkgdesc = %s\nlicense = GPL3\n",
                   name, version, bytes, desc);
  if (n <= 0 || n > MAX_INFO) return 0;
  for (unsigned i = 0; i < nlicenses; ++i) {
    if (!strcmp(licenses[i], "GPL3")) continue;
    int more = snprintf(metadata + n, sizeof metadata - n, "license = %s\n", licenses[i]);
    if (more <= 0 || more > MAX_INFO - n) return 0;
    n += more;
  }
  return n;
}

// POSIX ustar. Both paths, modes and sizes are bounded before formatting.
static void octal(unsigned char *dst, unsigned digits, unsigned value) {
  while (digits) {
    dst[--digits] = '0' + (value & 7);
    value >>= 3;
  }
}

static unsigned member(unsigned offset, const char *path, unsigned mode,
                       const void *data, unsigned n) {
  unsigned char *h = scratch + offset;
  memcpy(h, path, strlen(path));
  octal(h + 100, 7, mode);
  octal(h + 108, 7, 0);
  octal(h + 116, 7, 0);
  octal(h + 124, 11, n);
  octal(h + 136, 11, 0);
  memset(h + 148, ' ', 8);
  h[156] = '0';
  memcpy(h + 257, "ustar\0" "00", 8);
  unsigned sum = 0;
  for (unsigned i = 0; i < BLOCK; ++i) sum += h[i];
  octal(h + 148, 6, sum);
  h[154] = 0;
  memcpy(h + BLOCK, data, n);
  return offset + BLOCK + ((n + BLOCK - 1) & ~(BLOCK - 1));
}

#ifdef XOS_XAUR
// The sync client supplies normalized package metadata after static linking.
int xaur_package(const char *info_text) {
  unsigned length = strlen(info_text);
  if (length >= sizeof source) return 1;
  memcpy(source, info_text, length);
#else
int main(void) {
  int length = load_file(SOURCE, source, sizeof source - 1);
#endif
  if (!parse(length)) {
    puts("Invalid or unsupported " SOURCE);
    return 1;
  }
  int bytes = load_file(PAYLOAD, program, sizeof program);
  struct elf32_info info;
  if (bytes <= 0 || elf32_prepare_below(program, bytes, scratch, &info, ELF32_LINUX,
                                        APP_BASE + sizeof scratch)) {
    puts("Invalid or oversized " PAYLOAD);
    return 1;
  }
  int n = pkginfo(bytes);
  if (!n) return 1;
  char path[32] = "bin/";
  strcpy(path + 4, name);
  _Static_assert(PM_MAX_PAYLOAD + MAX_INFO + 4 * BLOCK + RECORD <= sizeof scratch,
                 "two headers, two terminators and record padding must fit");
  memset(scratch, 0, PM_MAX_PAYLOAD + MAX_INFO + 4 * BLOCK + RECORD);
  unsigned used = member(0, ".PKGINFO", 0644, metadata, n);
  used = member(used, path, 0755, program, bytes);
  unsigned size = ((used + 2 * BLOCK + RECORD - 1) / RECORD) * RECORD;
  if (!create_verified(INBOX, scratch, size)) {
    puts("Package write refused");
    return 1;
  }
  printf("Built %s %s in " INBOX "\n", name, version);
  return 0;
}
