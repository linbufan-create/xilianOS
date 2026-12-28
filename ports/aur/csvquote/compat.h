// SPDX-License-Identifier: GPL-3.0-only
// Local diagnostics keep build paths out of the ELF and check all streams.
#pragma once
#include <stdio.h>
#include <stdlib.h>
#include <getopt.h>

int getopt(int argc, char *const *argv, const char *spec);
extern int optopt;
FILE *csv_open(const char *path, const char *mode);

#ifdef XOS_CSVQUOTE_SOURCE
#define fopen csv_open
#define debug(...) ((void)0)
#define check(cond, ...) do { \
  if (!(cond)) { \
    fputs("csvquote: ", stderr); \
    fprintf(stderr, __VA_ARGS__); \
    fputs("\n", stderr); \
    goto error; \
  } \
} while (0)
#define sentinel(...) check(0, __VA_ARGS__)
#endif
