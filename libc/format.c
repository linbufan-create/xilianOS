// SPDX-License-Identifier: GPL-3.0-only
#include "internal.h"
#include <errno.h>
#include <stdarg.h>
#include <string.h>

struct output {
  FILE *stream;
  char *text;
  size_t capacity, count, used;
  char pending[80];
};

// Do not clear pending. The compact core does not implement REP STOS.
static void init(struct output *o, FILE *stream, char *text, size_t capacity) {
  o->stream = stream;
  o->text = text;
  o->capacity = capacity;
  o->count = o->used = 0;
}

static int flush(struct output *o) {
  if (!o->used) return 0;
  int rc = xlc_output(o->stream, o->pending, o->used);
  o->used = 0;
  return rc;
}

static int emit(struct output *o, char c) {
  if (o->count == INT32_MAX) {
    errno = EOVERFLOW;
    return -1;
  }
  if (o->stream) {
    o->pending[o->used++] = c;
    if (o->used == sizeof o->pending && flush(o)) return -1;
  } else if (o->count + 1 < o->capacity) {
    o->text[o->count] = c;
  }
  ++o->count;
  return 0;
}

static int format(struct output *o, const char *fmt, va_list ap) {
  while (*fmt) {
    char c = *fmt++;
    if (c != '%') {
      if (emit(o, c)) return -1;
      continue;
    }
    int zero = *fmt == '0';
    unsigned width = 0;
    while (*fmt >= '0' && *fmt <= '9') {
      width = width * 10 + (*fmt++ - '0');
      if (width > 4096) {
        errno = EOVERFLOW;
        return -1;
      }
    }
    c = *fmt++;
    char digits[12];
    const char *s = digits;
    unsigned len = 1;
    int negative = 0;
    if (c == 's') {
      s = va_arg(ap, const char *);
      len = strlen(s);
    } else if (c == 'c' || c == '%') {
      digits[0] = c == '%' ? '%' : (char)va_arg(ap, int);
    } else {
      unsigned value;
      unsigned radix = 10;
      if (c == 'd' || c == 'i') {
        int d = va_arg(ap, int);
        negative = d < 0;
        value = negative ? 0u - (unsigned)d : (unsigned)d;
      } else if (c == 'u' || c == 'x' || c == 'X') {
        value = va_arg(ap, unsigned);
        if (c != 'u') radix = 16;
      } else {
        errno = EINVAL;
        return -1;
      }
      const char *alphabet = c == 'X' ? "0123456789ABCDEF" : "0123456789abcdef";
      len = 0;
      do {
        digits[sizeof digits - ++len] = alphabet[value % radix];
        value /= radix;
      } while (value);
      s = digits + sizeof digits - len;
    }
    if (negative && zero && emit(o, '-')) return -1;
    while (width > len + negative) {
      if (emit(o, zero ? '0' : ' ')) return -1;
      --width;
    }
    if (negative && !zero && emit(o, '-')) return -1;
    for (unsigned i = 0; i < len; ++i)
      if (emit(o, s[i])) return -1;
  }
  return flush(o) ? -1 : (int)o->count;
}

int vfprintf(FILE *f, const char *fmt, va_list ap) {
  struct output out;
  init(&out, f, NULL, 0);
  return format(&out, fmt, ap);
}
int fprintf(FILE *f, const char *fmt, ...) {
  va_list ap;
  va_start(ap, fmt);
  int rc = vfprintf(f, fmt, ap);
  va_end(ap);
  return rc;
}
int printf(const char *fmt, ...) {
  struct output out;
  init(&out, stdout, NULL, 0);
  va_list ap;
  va_start(ap, fmt);
  int rc = format(&out, fmt, ap);
  va_end(ap);
  return rc;
}
int snprintf(char *buf, size_t size, const char *fmt, ...) {
  struct output out;
  init(&out, NULL, buf, size);
  va_list ap;
  va_start(ap, fmt);
  int rc = format(&out, fmt, ap);
  va_end(ap);
  if (size) buf[out.count < size ? out.count : size - 1] = 0;
  return rc;
}
