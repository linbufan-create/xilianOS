// SPDX-License-Identifier: GPL-3.0-only
// One contiguous heap for TinyCC and musl. Override Zig's weak threaded
// allocator, which reserves large chunks and uses atomic instructions.
#define XOS_INT80 1
#define malloc xt_malloc
#define realloc xt_realloc
#define calloc xt_calloc
#define free xt_free
#include "../../../libc/heap.c"

#undef malloc
#undef calloc
#undef realloc
#undef free

void *malloc(size_t n) { return xt_malloc(n ? n : 1); }
void *calloc(size_t n, size_t size) { return n && size ? xt_calloc(n, size) : xt_calloc(1, 1); }
void *realloc(void *p, size_t n) { return xt_realloc(p, n); }
void free(void *p) { xt_free(p); }
