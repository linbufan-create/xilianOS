// SPDX-License-Identifier: GPL-3.0-only
// Private text parsing helpers for grepcidr 2.0. No network devices or sockets.
#pragma once
#include <ctype.h>
#include <getopt.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

enum { AF_INET = 2, AF_INET6 = 10 };
struct in_addr { unsigned char bytes[4]; };
struct in6_addr { unsigned char bytes[16]; };
typedef int (*comparison)(const void *, const void *);

int inet_pton(int, const char *, void *);
int getopt(int, char *const *, const char *);
void qsort(void *, size_t, size_t, comparison);
void *bsearch(const void *, const void *, size_t, size_t, comparison);
char *strtok(char *, const char *);
size_t strspn(const char *, const char *);

static inline int isxdigit(int c) {
  return isdigit(c) || (c >= 'a' && c <= 'f') || (c >= 'A' && c <= 'F');
}

int grep_scan(const char *, const char *, ...);
int grep_main(int, char **);
FILE *grep_open(const char *, const char *);
char *grep_gets(char *, int, FILE *);
void *grep_resize(void *, size_t);

#ifdef XOS_GREPCIDR_SOURCE
#define main grep_main
#define sscanf grep_scan
#define fopen grep_open
#define fgets grep_gets
#define realloc grep_resize
#endif
