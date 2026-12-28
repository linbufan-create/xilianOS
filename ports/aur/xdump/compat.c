// SPDX-License-Identifier: GPL-3.0-only
// Linux i386 adapters for xfgusta/xdump v1.0.0, with its original MIT notice.
#include "compat.h"
#undef fopen
#undef fprintf
#undef exit
#include <ctype.h>
#include <errno.h>
#include <stdint.h>
#include <string.h>
#include <sys/stat.h>

const char xdump_license[] =
  "MIT License\n"
  "\n"
  "Copyright (c) 2021 Gustavo Costa\n"
  "\n"
  "Permission is hereby granted, free of charge, to any person obtaining a copy\n"
  "of this software and associated documentation files (the \"Software\"), to deal\n"
  "in the Software without restriction, including without limitation the rights\n"
  "to use, copy, modify, merge, publish, distribute, sublicense, and/or sell\n"
  "copies of the Software, and to permit persons to whom the Software is\n"
  "furnished to do so, subject to the following conditions:\n"
  "\n"
  "The above copyright notice and this permission notice shall be included in all\n"
  "copies or substantial portions of the Software.\n"
  "\n"
  "THE SOFTWARE IS PROVIDED \"AS IS\", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR\n"
  "IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,\n"
  "FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE\n"
  "AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER\n"
  "LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,\n"
  "OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE\n"
  "SOFTWARE.\n";

enum { MAX_WIDTH = 256 };
static int failed;

// All four numeric options use nonnegative decimal values. Reject a trailing
// suffix too: upstream checks errno but does not check the final character.
long strtol(const char *s, char **end, int base) {
  unsigned value = 0;
  *end = (char *)s;
  if (base != 10 || !isdigit(*s)) {
    errno = EINVAL;
    return 0;
  }
  while (isdigit(*s)) {
    unsigned digit = *s++ - '0';
    if (value > (INT32_MAX - digit) / 10u) {
      errno = EOVERFLOW;
      return 0;
    }
    value = value * 10 + digit;
  }
  if (*s) errno = EINVAL;
  *end = (char *)s;
  return (long)value;
}

int getopt(int argc, char *const *argv, const char *spec) {
  static const struct option none[] = {{0}};
  int key = getopt_long(argc, argv, spec, none, NULL);
  // Upstream allocates buffer[columns_opt] on the stack before doing any I/O.
  if (key == 'w') {
    char *end;
    errno = 0;
    long width = strtol(optarg, &end, 10);
    if (errno || width < 1 || width > MAX_WIDTH) {
      fprintf(stderr, "xdump: width must be 1..%d\n", MAX_WIDTH);
      return '?';
    }
  }
  return key;
}

int vprintf(const char *fmt, va_list ap) {
  // The upstream offset is long. The compact formatter accepts %x, not %lx.
  if (!strcmp(fmt, "%08lx")) return printf("%08x", (unsigned)va_arg(ap, long));
  return vfprintf(stdout, fmt, ap);
}

FILE *xdump_open(const char *path, const char *mode) {
  struct stat st;
  if (stat(path, &st)) return NULL;
  if (!S_ISREG(st.st_mode)) {
    errno = EINVAL;
    return NULL;
  }
  // Leave room for the per-column addition to a signed i386 long.
  if (st.st_size > INT32_MAX - MAX_WIDTH) {
    errno = EOVERFLOW;
    return NULL;
  }
  return fopen(path, mode);
}

// Upstream reports input errors via stderr, then exits with EXIT_SUCCESS.
// Keep processing later filenames, but signal failure to callers.
int xdump_error(FILE *stream, const char *fmt, ...) {
  failed = 1;
  va_list ap;
  va_start(ap, fmt);
  int rc = vfprintf(stream, fmt, ap);
  va_end(ap);
  return rc;
}

_Noreturn void xdump_exit(int status) {
  if (ferror(stdout)) {
    fprintf(stderr, "xdump: write failed\n");
    failed = 1;
  }
  exit(failed ? EXIT_FAILURE : status);
}
