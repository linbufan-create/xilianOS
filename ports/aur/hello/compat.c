// SPDX-License-Identifier: GPL-3.0-only
// GNU Hello's small gnulib surface, linked against the i386 int 0x80 libc.
#include "compat.h"
#undef exit

const char *program_name;
static void (*on_exit)(void);

void set_program_name(const char *name) {
  program_name = name;
  for (; *name; ++name) {
    if (*name == '/') program_name = name + 1;
  }
}

void emit_try_help(void) {
  fprintf(stderr, "Try '%s --help' for more information.\n", program_name);
}

void emit_bug_reporting_address(void) {
  fputs("\nReport bugs to: bug-hello@gnu.org\n"
        PACKAGE_NAME " home page: <https://www.gnu.org/software/hello/>\n"
        "General help using GNU software: <https://www.gnu.org/gethelp/>\n", stdout);
}

void version_etc(FILE *out, const char *command, const char *package, const char *version,
                 const char *a, const char *b, const char *c, const char *d, const char *end) {
  (void)end;
  fprintf(out, "%s (%s) %s\n", command, package, version);
  fputs("Copyright (C) 2026 Free Software Foundation, Inc.\n"
        "License GPLv3+: GNU GPL version 3 or later <https://gnu.org/licenses/gpl.html>.\n"
        "This is free software: you are free to change and redistribute it.\n"
        "There is NO WARRANTY, to the extent permitted by law.\n\n", out);
  fprintf(out, "Written by %s, %s, %s,\nand %s.\n", a, b, c, d);
}

int atexit(void (*fn)(void)) {
  if (on_exit) return -1;
  on_exit = fn;
  return 0;
}

_Noreturn void hello_exit(int status) {
  if (on_exit) on_exit();
  exit(status);
}

void close_stdout(void) {
  // libc writes synchronously and retains the error flag on short writes.
  if (ferror(stdout)) {
    fprintf(stderr, "%s: write error\n", program_name);
    exit(EXIT_FAILURE);
  }
}

void error(int status, int err, const char *format, ...) {
  fprintf(stderr, "%s: ", program_name);
  va_list args;
  va_start(args, format);
  vfprintf(stderr, format, args);
  va_end(args);
  if (err) fprintf(stderr, ": errno %d", err);
  fputs("\n", stderr);
  if (status) hello_exit(status);
}

void *xmalloc(size_t size) {
  void *p = malloc(size);
  if (!p) error(EXIT_FAILURE, errno, "memory exhausted");
  return p;
}

size_t mbsrtowcs(wchar_t *dest, const char **src, size_t limit, mbstate_t *state) {
  (void)state;
  for (size_t n = 0; n < limit; ++n) {
    unsigned char byte = **src;
    if (byte > CHAR_MAX) {
      errno = 84; // Linux i386 EILSEQ
      return (size_t)-1;
    }
    dest[n] = byte;
    if (!byte) {
      *src = NULL;
      return n;
    }
    ++*src;
  }
  return limit;
}

int wprintf(const wchar_t *fmt, const wchar_t *s) {
  if (fmt[0] != '%' || fmt[1] != 'l' || fmt[2] != 's' || fmt[3] != '\n' || fmt[4]) {
    error(EXIT_FAILURE, EINVAL, "unsupported wide format");
  }
  int n = 0;
  while (*s) {
    if (putchar(*s++) == EOF) return -1;
    ++n;
  }
  return putchar('\n') == EOF ? -1 : n + 1;
}
