// SPDX-License-Identifier: GPL-3.0-only
// Private declarations and substitutions for the pinned upstream xdump.c.
#pragma once
#include <ctype.h>
#include <getopt.h>
#include <string.h>
#include <stdio.h>
#include <stdlib.h>
#include "internal.h"

// Clang turns the inlined whitespace ranges into BT, absent on the compact core.
static inline int xdump_space(int c) { return c && strchr(" \f\n\r\t\v", c); }
#define isspace xdump_space
static inline int isprint(int c) { return c >= 32 && c <= 126; }
static inline int fileno(FILE *stream) { return stream->fd; }

// The board uses a plain console and has no process color configuration.
// The unused XDUMP_COLORS parser is discarded at link time.
#define getenv(key) ((char *)0)
#define isatty(fd) 0
char *strtok(char *, const char *);

int getopt(int, char *const *, const char *);
long strtol(const char *, char **, int);
int vprintf(const char *, va_list);
FILE *xdump_open(const char *, const char *);
int xdump_error(FILE *, const char *, ...);
_Noreturn void xdump_exit(int);
#define fopen xdump_open
#define fprintf xdump_error
#define exit xdump_exit
