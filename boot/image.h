// SPDX-License-Identifier: GPL-3.0-only
// XOS1: little-endian load address, byte length and IEEE CRC32 of flat kernel.
#include <stdint.h>
#define XOS_MAX_KERNEL 0x30000u
static int image_ok(const uint8_t *p, unsigned size) {
  if (size <= 16 || size > XOS_MAX_KERNEL + 16) return 0;
  if (le32(p) != 0x31534f58 || le32(p + 4) != 0x2000 || le32(p + 8) != size - 16) return 0;
  unsigned crc = ~0u;
  for (unsigned i = 16; i < size; ++i) {
    crc ^= p[i];
    for (unsigned j = 0; j < 8; ++j)
      crc = (crc >> 1) ^ ((0u - (crc & 1u)) & 0xedb88320u);
  }
  return ~crc == le32(p + 12);
}
