// SPDX-License-Identifier: GPL-3.0-only
// First fit in one contiguous brk arena. Only this allocator may move the break.
#include "internal.h"
#include <stdlib.h>
#include <string.h>
#include <errno.h>

struct block {
  size_t size;
  int available;
  struct block *prev, *next;
};
_Static_assert(sizeof(struct block) == 16, "i386 heap alignment");
static struct block *first, *last;

static void join(struct block *b) {
  struct block *n = b->next;
  b->size += sizeof *n + n->size;
  b->next = n->next;
  if (b->next) b->next->prev = b;
  else last = b;
}

void *malloc(size_t size) {
  if (!size) return NULL;
  if (size > SIZE_MAX - 15) goto fail;
  size = (size + 15) & ~15u;
  for (struct block *b = first; b; b = b->next) {
    if (!b->available || b->size < size) continue;
    if (b->size - size >= sizeof *b + 16) {
      struct block *tail = (struct block *)((char *)(b + 1) + size);
      tail->prev = b;
      tail->next = b->next;
      tail->available = 1;
      tail->size = b->size - size - sizeof *b;
      if (tail->next) tail->next->prev = tail;
      else last = tail;
      b->next = tail;
      b->size = size;
    }
    b->available = 0;
    return b + 1;
  }
  uintptr_t start = xos_brk(xlc_api, 0);
  if (size > UINTPTR_MAX - start - sizeof(struct block)) goto fail;
  uintptr_t end = start + sizeof(struct block) + size;
  if (xos_brk(xlc_api, end) != end) goto fail;
  struct block *b = (struct block *)start;
  b->size = size;
  b->available = 0;
  b->prev = last;
  b->next = NULL;
  if (last) last->next = b;
  else first = b;
  last = b;
  return b + 1;
fail:
  errno = ENOMEM;
  return NULL;
}

void free(void *ptr) {
  if (!ptr) return;
  struct block *b = (struct block *)ptr - 1;
  b->available = 1;
  if (b->next && b->next->available) join(b);
  if (b->prev && b->prev->available) {
    b = b->prev;
    join(b);
  }
  if (b == last) {
    struct block *prev = b->prev;
    if (xos_brk(xlc_api, (uintptr_t)b) == (uintptr_t)b) {
      last = prev;
      if (last) last->next = NULL;
      else first = NULL;
    }
  }
}

void *calloc(size_t count, size_t size) {
  if (count && size > SIZE_MAX / count) {
    errno = ENOMEM;
    return NULL;
  }
  size_t n = count * size;
  void *ptr = malloc(n);
  return ptr ? memset(ptr, 0, n) : NULL;
}

void *realloc(void *ptr, size_t size) {
  if (!ptr) return malloc(size);
  if (!size) {
    free(ptr);
    return NULL;
  }
  size_t old = ((struct block *)ptr - 1)->size;
  if (size <= old) return ptr;
  void *p = malloc(size);
  if (!p) return NULL;
  memcpy(p, ptr, old);
  free(ptr);
  return p;
}
