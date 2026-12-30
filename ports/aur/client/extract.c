// SPDX-License-Identifier: GPL-3.0-only
// One gzip member containing regular files in a strict ustar subset.
// Roll back only entries exclusively created by this invocation.
#include <ctype.h>
#include <errno.h>
#include <sys/stat.h>
#include <tinf.h>
#include "repo.h"
#include "../guest/files.h"

enum { MEMBER_LIMIT = 24, BLOCK = 512, NODES = 64 };
static unsigned char compressed[96*1024], tar[256*1024];
static struct member {
  char name[81];
  unsigned directory, offset, size;
} members[MEMBER_LIMIT];
static struct created {
  char path[MAX_PATH];
  unsigned directory;
} journal[NODES];
static unsigned used, entries;

static int zeros(const unsigned char *data, unsigned n) {
  while (n--) if (*data++) return 0;
  return 1;
}

static int number(const unsigned char *s, unsigned n, unsigned *out) {
  unsigned i = 0, v = 0;
  while (i < n && s[i] == ' ') ++i;
  if (i == n || s[i] < '0' || s[i] > '7') return 0;
  while (i < n && s[i] >= '0' && s[i] <= '7') {
    if (v > (~0u >> 3)) return 0;
    v = v * 8 + s[i++] - '0';
  }
  if (i == n) return 0;
  for (; i < n; ++i) if (s[i] && s[i] != ' ') return 0;
  *out = v;
  return 1;
}

static int safe_name(const char *s) {
  for (;;) {
    unsigned n = 0;
    while (s[n] && s[n] != '/') {
      if (!isalnum(s[n]) && !strchr("+_.-", s[n])) return 0;
      ++n;
    }
    if (!n || n > 63 || (s[0] == '.' && (n == 1 || (n == 2 && s[1] == '.')))) return 0;
    if (!s[n]) return 1;
    s += n + 1;
  }
}

static int parse(unsigned length) {
  unsigned cursor = 0, files = 0;
  entries = 0;
  while (length - cursor >= 2 * BLOCK) {
    const unsigned char *h = tar + cursor;
    if (zeros(h, BLOCK)) return files && zeros(h + BLOCK, length - cursor - BLOCK);
    cursor += BLOCK;
    if (entries == MEMBER_LIMIT || memcmp(h + 257, "ustar\0" "00", 8) ||
        !zeros(h + 157, 100) || !zeros(h + 345, BLOCK - 345) ||
        (h[156] && h[156] != '0' && h[156] != '5')) return 0;
    unsigned expected, sum = 0;
    for (unsigned i = 0; i < BLOCK; ++i) sum += (i >= 148 && i < 156) ? ' ' : h[i];
    if (!number(h + 148, 8, &expected) || sum != expected) return 0;
    struct member *m = &members[entries];
    m->directory = h[156] == '5';
    unsigned len = 0;
    while (len < 100 && h[len]) ++len;
    if (!zeros(h + len, 100 - len)) return 0;
    if (len && m->directory && h[len-1] == '/') --len;
    if (!len || len >= sizeof m->name) return 0;
    memcpy(m->name, h, len);
    m->name[len] = 0;
    if (!safe_name(m->name)) return 0;
    for (unsigned i = 0; i < entries; ++i)
      if (!strcmp(members[i].name, m->name)) return 0;
    if (!number(h + 124, 12, &m->size) || m->size > length - cursor ||
        (m->directory && m->size)) return 0;
    unsigned padded = (m->size + BLOCK - 1) & ~(BLOCK - 1);
    if (!zeros(tar + cursor + m->size, padded - m->size)) return 0;
    m->offset = cursor;
    cursor += padded;
    if (!m->directory) ++files;
    ++entries;
  }
  return 0;
}

static int unpack(const char *name) {
  char path[MAX_PATH];
  snprintf(path, sizeof path, REPO "/%s/src.tar.gz", name);
  int n = load_file(path, compressed, sizeof compressed);
  if (n < 18) return 0;
  unsigned size = sizeof tar;
  if (tinf_gzip_uncompress(tar, &size, compressed, n) != TINF_OK || size % BLOCK) return 0;
  return parse(size);
}

static int directory(const char *path, int fresh) {
  if (used == NODES) return 0;
  if (mkdir(path, 0755)) {
    struct stat st;
    return !fresh && errno == EEXIST && !stat(path, &st) && S_ISDIR(st.st_mode);
  }
  strcpy(journal[used].path, path);
  journal[used++].directory = 1;
  return 1;
}

static int write_tree(const char *name) {
  char path[MAX_PATH];
  int base = snprintf(path, sizeof path, OUT "/%s", name);
  if (!directory(path, 1)) return 0;
  for (unsigned i = 0; i < entries; ++i) {
    struct member *m = members + i;
    path[base] = '/';
    strcpy(path + base + 1, m->name);
    for (char *p = path + base + 1; *p; ++p) {
      if (*p == '/') {
        *p = 0;
        if (!directory(path, 0)) return 0;
        *p = '/';
      }
    }
    if (m->directory) {
      if (!directory(path, 0)) return 0;
    } else {
      if (used == NODES || !create_verified(path, tar + m->offset, m->size)) return 0;
      strcpy(journal[used].path, path);
      journal[used++].directory = 0;
    }
  }
  return 1;
}

// The journal contains only paths created by this invocation.
int discard_sources(void) {
  int failed = 0;
  while (used) {
    const struct created *item = &journal[--used];
    if (item->directory ? rmdir(item->path) : unlink(item->path)) {
      printf("Check incomplete path: %s\n", item->path);
      failed = 1;
    }
  }
  return failed;
}

int extract(const char **names, unsigned count) {
  if (!directory(OUT, 0)) {
    puts("Cannot create " OUT);
    return 1;
  }
  for (unsigned i = 0; i < count; ++i) {
    int valid = unpack(names[i]);
    if (!valid || !write_tree(names[i])) {
      printf("%s: %s\n", valid ? "Output unavailable" : "Invalid source archive", names[i]);
      discard_sources();
      return 1;
    }
  }
  for (unsigned i = 0; i < count; ++i) printf("Extracted " OUT "/%s\n", names[i]);
  return 0;
}
