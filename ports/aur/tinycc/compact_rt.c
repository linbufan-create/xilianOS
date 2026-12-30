// SPDX-License-Identifier: GPL-3.0-only
// Private to xtcc. A single-threaded compiler owns every stream and lock.
#define _GNU_SOURCE
#include <stdio.h>
#include <stdlib.h>

int __lockfile(FILE *f) { (void)f; return 0; }
void __unlockfile(FILE *f) { (void)f; }
void __lock(volatile int *lock) {
  if (*lock) _Exit(125);
  *lock = 1;
}
void __unlock(volatile int *lock) { *lock = 0; }
int putc(int c, FILE *f) { return putc_unlocked(c, f); }
int fputc(int c, FILE *f) { return putc_unlocked(c, f); }
int putchar(int c) { return putc_unlocked(c, stdout); }

// Avoid compiler-rt's unsupported BSR sequences. The prefix of a 64-bit
// numerator has at most 63 bits before the last shift.
typedef unsigned long long u64;
u64 __udivmoddi4(u64 n, u64 d, u64 *rem) {
  if (!d) _Exit(125);
  u64 q = 0, r = 0;
  for (unsigned i = 0; i < 64; ++i) {
    r = (r << 1) | (n >> 63);
    n <<= 1;
    q <<= 1;
    if (r >= d) {
      r -= d;
      q |= 1;
    }
  }
  if (rem) *rem = r;
  return q;
}
u64 __udivdi3(u64 n, u64 d) { return __udivmoddi4(n, d, NULL); }
u64 __umoddi3(u64 n, u64 d) {
  u64 r;
  __udivmoddi4(n, d, &r);
  return r;
}
static u64 magnitude(long long v) { return v < 0 ? 0 - (u64)v : (u64)v; }
long long __divdi3(long long n, long long d) {
  u64 q = __udivdi3(magnitude(n), magnitude(d));
  return (n < 0) == (d < 0) ? q : 0 - q;
}
long long __moddi3(long long n, long long d) {
  u64 r = __umoddi3(magnitude(n), magnitude(d));
  return n < 0 ? 0 - r : r;
}

// Same constant-stack heapsort as ports/aur/grepcidr/compat.c.
static void swap(unsigned char *a, unsigned char *b, size_t width) {
  while (width--) {
    unsigned char tmp = *a;
    *a++ = *b;
    *b++ = tmp;
  }
}
void qsort(void *base, size_t n, size_t width, int (*cmp)(const void *, const void *)) {
  unsigned char *p = base;
  size_t first = n / 2;
  while (n > 1) {
    if (first) --first;
    else swap(p, p + --n * width, width);
    size_t i = first;
    while (i < n / 2) {
      size_t child = 2*i + 1;
      if (child+1 < n && cmp(p + child*width, p + (child+1)*width) < 0) ++child;
      if (cmp(p + i*width, p + child*width) >= 0) break;
      swap(p + i*width, p + child*width, width);
      i = child;
    }
  }
}
