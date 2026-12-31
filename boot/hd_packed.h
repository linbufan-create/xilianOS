// SPDX-License-Identifier: GPL-3.0-only
// XLC1 wraps a complete XOS1 image in one raw LZ4 block for slot C only.
// Include after image.h and spi.h. Input and output must be disjoint.
#include "unpack.h"

static int hd_packed_header(const uint8_t *p) {
  unsigned full = image_word(p + 4), bytes = image_word(p + 8);
  return image_word(p) == 0x31434c58 && full > 16 && full <= XOS_MAX_KERNEL + 16 &&
         bytes && bytes <= HALF_SLOT - 16;
}

static int hd_expand(const uint8_t *p, unsigned size, uint8_t *stage) {
  if (size < 16 || !hd_packed_header(p) || image_word(p + 8) != size - 16 ||
      image_crc(p + 16, size - 16) != image_word(p + 12)) return 0;
  unsigned full = image_word(p + 4);
  return unpack(p + 16, size - 16, stage, full) == full && image_ok(stage, full);
}
