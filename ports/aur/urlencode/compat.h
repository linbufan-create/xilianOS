// SPDX-License-Identifier: GPL-3.0-only
// Private declarations for AquilaIrreale/urlencode 1.6.0.
#pragma once
#include <stdio.h>
#include <getopt.h>
extern int optopt;
int getopt(int, char *const *, const char *);
int url_getchar(void);
int url_pair(char *);
unsigned url_byte(const char *);
int url_main(int, char **);
static inline int isprint(int c) { return c >= 32 && c <= 126; }
static inline int isxdigit(int c) {
  return (c >= '0' && c <= '9') || ((c | 32) >= 'a' && (c | 32) <= 'f');
}

#ifdef XOS_URLENCODE_SOURCE
#define main url_main
#define getchar url_getchar
// These are the two fixed input conversions in the pinned source.
#define scanf(fmt, s) url_pair(s)
#define sscanf(s, fmt, dest) (*(dest) = url_byte(s))
#endif
