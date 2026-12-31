// SPDX-License-Identifier: GPL-3.0-only
// XOS1: little-endian load address, byte length and IEEE CRC32 of flat kernel.
#include <stdint.h>
#define XOS_MAX_KERNEL 0x30000u
static uint32_t image_word(const uint8_t *p) {
  return p[0] | ((uint32_t)p[1] << 8) | ((uint32_t)p[2] << 16) | ((uint32_t)p[3] << 24);
}
static uint32_t image_crc(const uint8_t *p, unsigned size) {
  unsigned crc = ~0u;
  for (unsigned i = 0; i < size; ++i) {
    crc ^= p[i];
    for (unsigned j = 0; j < 8; ++j)
      crc = (crc >> 1) ^ ((0u - (crc & 1u)) & 0xedb88320u);
  }
  return ~crc;
}
static int image_ok(const uint8_t *p, unsigned size) {
  if (size <= 16 || size > XOS_MAX_KERNEL + 16) return 0;
  if (image_word(p) != 0x31534f58 || image_word(p + 4) != 0x2000 || image_word(p + 8) != size - 16) return 0;
  return image_crc(p + 16, size - 16) == image_word(p + 12);
}
