// SPDX-License-Identifier: GPL-3.0-only
// Bounded text streams for the Linux i386 XilianOS libc.
#include "compat.h"
#include <sys/stat.h>

static FILE *input;
static int preview = EOF;

_Noreturn void sed_fail(const char *reason) {
  fprintf(stderr, "minised: %s\n", reason);
  exit(2);
}

void sed_expression(const char *expr) {
  // Limit the combined input to the upstream fixed command and regex pools.
  static unsigned budget = 192;
  int escaped = 0;
  for (; *expr; ++expr) {
    if (!budget-- || (*expr != '\t' && (*expr < ' ' || *expr > '~')))
      sed_fail("expected short ASCII expressions");
    if (escaped && *expr == '0') sed_fail("invalid escape");
    escaped = !escaped && *expr == '\\';
  }
  if (escaped) sed_fail("incomplete escape");
}

int sed_number(const char *s) {
  // An occurrence beyond the maximum line length can never match.
  int n = 0;
  while (isdigit(*s) && n <= 4000) n = 10 * n + (*s++ - '0');
  return n;
}

// Use a private input stream instead of redirecting descriptor zero.
void sed_open(const char *path) {
  struct stat st;
  if (input && input != stdin) fclose(input);
  if (stat(path, &st) || !S_ISREG(st.st_mode) || !(input = fopen(path, "r"))) {
    fprintf(stderr, "minised: cannot open %s\n", path);
    exit(2);
  }
  preview = EOF;
}

int sed_peek(void) {
  if (preview == EOF) preview = fgetc(input);
  if (ferror(input)) sed_fail("read failed");
  return preview;
}

char *sed_line(char *buf, int size, FILE *stream) {
  (void)stream;
  int i = 0;
  for (;;) {
    int c = sed_peek();
    if (c == EOF && !i) return NULL;
    if (c == EOF) break;
    if (i >= size - 1) sed_fail("line too long");
    if (!c) sed_fail("binary input");
    buf[i++] = (char)c;
    preview = EOF;
    if (c == '\n') break;
  }
  buf[i] = 0;
  return buf;
}

int main(int argc, char **argv) {
  input = stdin;
  int rc = sed_main(argc, argv);
  if (input != stdin) fclose(input);
  if (ferror(stdout)) sed_fail("write failed");
  return rc;
}
