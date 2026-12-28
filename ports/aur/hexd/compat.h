// SPDX-License-Identifier: GPL-3.0-only
// Linux i386 adapters for the pinned FireyFly/hexd translation unit.
#pragma once
#include <ctype.h>
#include <getopt.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

_Noreturn void errx(int, const char *, ...);
_Noreturn void err(int, const char *, ...);
void warnx(const char *, ...);
void warn(const char *, ...);
int isatty(int);
int getopt(int argc, char *const *argv, const char *spec);
static inline int isprint(int ch) { return ch >= 32 && ch < 127; }
size_t strcspn(const char *s, const char *stop);
char *strtok(char *s, const char *delims);
char *getenv(const char *key);
int hexd_sgr(const char *s);
int hexd_number(const char *s, char **end, int base);
int hexd_width(const char *s, int columns);
FILE *hexd_open(const char *path, const char *mode);
int hexd_main(int argc, char **argv);

#ifdef XOS_HEXD_SOURCE
#define main hexd_main
#define fopen hexd_open
#define fseeko fseek
#define strtoimax hexd_number
#endif
