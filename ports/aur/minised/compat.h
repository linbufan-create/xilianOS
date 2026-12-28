// SPDX-License-Identifier: GPL-3.0-only
// Private minised adapters. No writeable files or external script loading.
#pragma once
#include <ctype.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

_Noreturn void sed_fail(const char *reason);
void sed_expression(const char *expr);
void sed_open(const char *path);
char *sed_line(char *buf, int size, FILE *stream);
int sed_peek(void);
int sed_main(int argc, char **argv);
int sed_number(const char *s);

#ifdef XOS_MINISED_SOURCE
#define main sed_main
#define atoi sed_number
#define isprint(c) ((unsigned)(c) - 32u < 95u)
#define getc fgetc
#define putc(c, stream) sed_putc((c), (stream))
#define fgets sed_line
// Only the named input in execute() is opened by the port, through sed_open.
// Block all opens from commands and script files, even for redirected paths.
#define fopen(path, mode) (sed_fail("file commands disabled"), (FILE *)0)
static inline void sed_putc(int c, FILE *stream) {
  unsigned char byte = (unsigned char)c;
  if (fwrite(&byte, 1, 1, stream) != 1) sed_fail("write failed");
}
#endif
