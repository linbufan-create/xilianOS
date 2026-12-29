// SPDX-License-Identifier: GPL-3.0-only
#ifndef XLC_STDLIB_H
#define XLC_STDLIB_H
#include <stddef.h>
#define EXIT_SUCCESS 0
#define EXIT_FAILURE 1
void *malloc(size_t);
void free(void *);
void *calloc(size_t, size_t);
void *realloc(void *, size_t);
_Noreturn void exit(int);
#endif
