// SPDX-License-Identifier: GPL-3.0-only
// Private XilianOS adapters for John Walker's qprint 1.1.
#pragma once
#include <getopt.h>
#include <stdio.h>
#include <stdlib.h>

int qp_options(int argc, char *const *argv);
FILE *qp_open(const char *path, const char *mode);
int qp_getc(FILE *stream);
void qp_ungetc(int c, FILE *stream);
void qp_putc(int c, FILE *stream);
int qp_main(int argc, char **argv);

#ifdef XOS_QPRINT_SOURCE
#define PRODUCT "qprint"
#define VERSION "1.1"
#define HAVE_STRING_H 1
#define HAVE_GETOPT 1
#define HAVE_UNISTD_H 1
#define SIZEOF_UNSIGNED_LONG 4
#define SIZEOF_UNSIGNED_LONG_LONG 8
#define main qp_main
#define fopen qp_open
#define getc qp_getc
#define ungetc qp_ungetc
#define putc qp_putc
#endif
