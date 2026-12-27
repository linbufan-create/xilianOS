// SPDX-License-Identifier: GPL-3.0-only
// A single raw LZ4 block, no dictionary or frame headers. The source and
// destination are disjoint. Check each run before consuming or producing it.
#ifndef XOS_UNPACK_H
#define XOS_UNPACK_H
#include <stdint.h>

static int run_length(const uint8_t **src, const uint8_t *end, unsigned *n) {
  if (*n < 15) return 1;
  unsigned extra;
  do {
    if (*src == end) return 0;
    extra = *(*src)++;
    if (*n > UINT32_MAX - extra) return 0;
    *n += extra;
  } while (extra == 255);
  return 1;
}

static unsigned unpack(const uint8_t *src, unsigned size, uint8_t *dst, unsigned limit) {
  const uint8_t *end = src + size;
  unsigned used = 0;
  while (src < end) {
    unsigned token = *src++;
    unsigned literal = token >> 4;
    if (!run_length(&src, end, &literal) || literal > (unsigned)(end - src) ||
        literal > limit - used) return 0;
    while (literal--) dst[used++] = *src++;
    if (src == end) return used;
    if (end - src < 2) return 0;
    unsigned distance = src[0] + (src[1] << 8);
    src += 2;
    if (!distance || distance > used) return 0;
    unsigned match = token & 15;
    if (!run_length(&src, end, &match) || limit - used < 4 ||
        match > limit - used - 4) return 0;
    match += 4;
    // Overlap repeats the already decoded prefix (including distance one).
    while (match--) {
      dst[used] = dst[used - distance];
      ++used;
    }
  }
  return 0;
}
#endif
