// SPDX-License-Identifier: GPL-3.0-only
// Linux i386 adapters for the original grepcidr 2.0 matching and file loops.
#include "compat.h"
#include <errno.h>
#include <stdarg.h>
#include <sys/stat.h>

int getopt(int argc, char *const *argv, const char *spec) {
  static const struct option none[] = {{0}};
  return getopt_long(argc, argv, spec, none, NULL);
}

char *strtok(char *s, const char *delims) {
  static char *cursor;
  if (s) cursor = s;
  char *word;
  do { word = strsep(&cursor, delims); } while (word && !*word);
  return word;
}

size_t strspn(const char *s, const char *allowed) {
  size_t i = 0;
  while (s[i] && strchr(allowed, s[i])) ++i;
  return i;
}

// Only the four decimal patterns used in grepcidr.c. Decimal conversions
// preserve the upstream prefix match, e.g. a trailing pattern-file comment.
int grep_scan(const char *s, const char *fmt, ...) {
  va_list args;
  va_start(args, fmt);
  int fields = 0;
  while (*fmt) {
    if (*fmt == ' ') {
      while (isspace(*s)) ++s;
      ++fmt;
    } else if (*fmt != '%') {
      if (*s++ != *fmt++) break;
    } else {
      ++fmt;
      while (isspace(*s)) ++s;
      int minus = *s == '-';
      if (minus || *s == '+') ++s;
      if (!isdigit(*s)) break;
      unsigned value = 0;
      do {
        // The largest usable component is 255. Saturate invalid fields so
        // oversized values cannot wrap to a valid address or prefix length.
        if (value < 256) value = value * 10 + (*s - '0');
        ++s;
      } while (isdigit(*s));
      if (*fmt == 'u') *va_arg(args, unsigned *) = minus ? 0u - value : value;
      else *va_arg(args, int *) = minus ? -(int)value : (int)value;
      ++fmt;
      ++fields;
    }
  }
  va_end(args);
  return fields;
}

static int ipv4(const char *s, unsigned char *out) {
  for (unsigned i = 0; i < 4; ++i) {
    if (!isdigit(*s) || (*s == '0' && isdigit(s[1]))) return 0;
    unsigned part = 0;
    do {
      part = part * 10 + (*s++ - '0');
      if (part > 255) return 0;
    } while (isdigit(*s));
    out[i] = (unsigned char)part;
    if (i != 3 && *s++ != '.') return 0;
  }
  return !*s;
}

// Consume up to eight hextets. Track a single "::" as the insertion point
// for omitted zero bytes. An embedded dotted address occupies the last four.
int inet_pton(int family, const char *s, void *dst) {
  unsigned char *out = dst;
  if (family == AF_INET) return ipv4(s, out);
  if (family != AF_INET6) return -1;
  unsigned used = 0, gap = 17;
  if (*s == ':') {
    if (s[1] != ':') return 0;
    gap = 0;
    s += 2;
  }
  while (*s) {
    if (used == 16 || !isxdigit(*s)) return 0;
    const char *first = s;
    unsigned word = 0;
    while (isxdigit(*s)) {
      if (s - first == 4) return 0;
      unsigned c = *s++;
      word = (word << 4) | (isdigit(c) ? c - '0' : (c | 32) - 'a' + 10);
    }
    if (*s == '.') {
      if (used > 12 || !ipv4(first, out + used)) return 0;
      used += 4;
      break;
    }
    out[used++] = (unsigned char)(word >> 8);
    out[used++] = (unsigned char)word;
    if (!*s) break;
    if (*s++ != ':' || !*s) return 0;
    if (*s == ':') {
      if (gap != 17) return 0;
      gap = used;
      ++s;
    }
  }
  if (gap == 17) return used == 16;
  if (used == 16) return 0;
  memmove(out + gap + (16-used), out + gap, used-gap);
  memset(out + gap, 0, 16-used);
  return 1;
}

static void swap(unsigned char *a, unsigned char *b, size_t width) {
  while (width--) {
    unsigned char tmp = *a;
    *a++ = *b;
    *b++ = tmp;
  }
}

// Heap sort keeps stack use independent of the number of patterns.
void qsort(void *base, size_t n, size_t width, comparison cmp) {
  unsigned char *p = base;
  size_t first = n / 2;
  while (n > 1) {
    if (first) --first;
    else swap(p, p + --n * width, width);
    size_t i = first;
    while (i < n / 2) {
      size_t child = 2*i + 1;
      if (child+1 < n && cmp(p + child*width, p + (child+1)*width) < 0) ++child;
      if (cmp(p + i*width, p + child*width) >= 0) break;
      swap(p + i*width, p + child*width, width);
      i = child;
    }
  }
}

void *bsearch(const void *key, const void *base, size_t n, size_t width, comparison cmp) {
  const unsigned char *p = base;
  size_t left = 0;
  while (left < n) {
    size_t i = left + (n - left) / 2;
    int order = cmp(key, p + i*width);
    if (order < 0) n = i;
    else if (order > 0) left = i + 1;
    else return (void *)(p + i*width);
  }
  return NULL;
}

// Only regular named input files. Stdin remains available when omitted.
FILE *grep_open(const char *path, const char *mode) {
  struct stat st;
  if (stat(path, &st)) return NULL;
  if (!S_ISREG(st.st_mode)) {
    errno = EINVAL;
    return NULL;
  }
  return fopen(path, mode);
}

char *grep_gets(char *buf, int n, FILE *stream) {
  char *line = fgets(buf, n, stream);
  if (ferror(stream)) {
    fputs("grepcidr: read failed\n", stderr);
    exit(2);
  }
  return line;
}

// The upstream pattern array insertions assume realloc always succeeds.
void *grep_resize(void *ptr, size_t n) {
  void *p = realloc(ptr, n);
  if (!p) {
    fputs("grepcidr: Fatal error: out of memory!\n", stderr);
    exit(2);
  }
  return p;
}

int main(int argc, char **argv) {
  int result = grep_main(argc, argv);
  if (ferror(stdout)) {
    fputs("grepcidr: write failed\n", stderr);
    return 2;
  }
  return result;
}
