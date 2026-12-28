// SPDX-License-Identifier: GPL-3.0-only
// Private libc and option glue for the bgrep 1.0 translation units.
#pragma once
#include <ctype.h>
#include <errno.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/types.h>

typedef enum { LONGINT_OK, LONGINT_INVALID } strtol_error;
enum { BG_LIMIT = 4096 };
#define MIN(a,b) ((a) < (b) ? (a) : (b))
#define MAX(a,b) ((a) > (b) ? (a) : (b))
#define quote(s) (s)
#include "bgrep.h"

void error(int status, int errnum, const char *fmt, ...);
void *xmalloc(size_t size);
void *xrealloc(void *ptr, size_t size);
void *xmemdup(const void *src, size_t size);
size_t strcspn(const char *str, const char *reject);
int searchfile(const char *filename, int fd, const struct byte_pattern *pattern);
