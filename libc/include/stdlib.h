// SPDX-License-Identifier: GPL-3.0-only
#ifndef XLC_STDLIB_H
#define XLC_STDLIB_H
#include <stddef.h>
void *malloc(size_t);
void free(void *);
void *calloc(size_t, size_t);
void *realloc(void *, size_t);
_Noreturn void exit(int);
#endif
