// SPDX-License-Identifier: GPL-3.0-only
// Read-only input extension and checked field parsing for fex 2.0.0.
#include "compat.h"
#include <sys/stat.h>
#include <ctype.h>

static FILE *input;

_Noreturn void fex_die(const char *reason) {
  fprintf(stderr, "fex: %s\n", reason);
  exit(1);
}

void *fex_checked(void *ptr) {
  if (!ptr) fex_die("out of memory");
  return ptr;
}

int fex_line(char *buf, int size) {
  int n = 0, c;
  while ((c = fgetc(input)) != EOF && c != '\n') {
    if (!c) fex_die("embedded NUL");
    if (n >= size - 1) fex_die("line too long");
    buf[n++] = (char)c;
  }
  if (ferror(input)) fex_die("read failed");
  buf[n] = 0;
  return (n || c != EOF) ? n : -1;
}

int fex_span(const char *str, const char *sep) {
  int n = 0;
  while (str[n] && !strchr(sep, str[n])) ++n;
  return n;
}

char *fex_index(char **format) {
  char *start = *format;
  if (**format == '-') ++*format;
  while (isdigit(**format)) ++*format;
  return fex_checked(strndup(start, (size_t)(*format - start)));
}

int fex_number(const char *str) {
  int neg = *str == '-';
  if (neg) ++str;
  int n = 0;
  if (!*str) fex_die("bad index");
  while (*str) {
    if (!isdigit(*str) || n > 1000000) fex_die("bad index");
    n = n * 10 + (*str++ - '0');
  }
  return neg ? -n : n;
}

int main(int argc, char **argv) {
  input = stdin;
  if (argc > 1 && !strcmp(argv[1], "-f")) {
    struct stat st;
    if (argc < 4) fex_die("expected -f file selector");
    if (stat(argv[2], &st) || !S_ISREG(st.st_mode) || !(input = fopen(argv[2], "r")))
      fex_die("cannot open input");
    argv[2] = argv[0];
    argv += 2;
    argc -= 2;
  }
  int rc = fex_main(argc, argv);
  if (input != stdin) fclose(input);
  if (ferror(stdout)) fex_die("write failed");
  return rc;
}
