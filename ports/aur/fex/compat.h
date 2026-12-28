// SPDX-License-Identifier: GPL-3.0-only
#pragma once
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "fex.h"

int fex_main(int argc, char **argv);
_Noreturn void fex_die(const char *reason);
void *fex_checked(void *ptr);
int fex_line(char *buf, int size);
int fex_number(const char *str);
char *fex_index(char **format);
int fex_span(const char *str, const char *sep);

#ifdef XOS_FEX_SOURCE
#define FEX_VERSION "2.0.0"
#define main fex_main
#define malloc(n) fex_checked(malloc(n))
#define realloc(p,n) fex_checked(realloc(p,n))
#define strdup(s) fex_checked(strdup(s))
#define strcspn fex_span
#endif
