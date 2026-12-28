// SPDX-License-Identifier: GPL-3.0-only
// Two XOS1 images share one fixed NOR window. No runtime writes.
// During the first half read a single uppercase UART key can override boot.
#include "spi.h"
#include <string.h>

enum boot_source { BOOT_B, BOOT_A, BOOT_SD, BOOT_UART };

static int pair_header(const uint8_t *p) {
  unsigned n = image_word(p + 8);
  return image_word(p) == 0x31534f58 && image_word(p + 4) == 0x2000 &&
         n && n <= HALF_SLOT - 16 && n <= XOS_MAX_KERNEL;
}

static enum boot_source load_pair(uint8_t *stage) {
  // B occupies 0x40000..0x5ffff, A occupies 0x60000..0x7ffff.
  // The handoff trampoline starts at 0x80000. Keep each read in its half.
  uint8_t *backup = stage + HALF_SLOT;
  if (nor_id() != 0x0b4017) return BOOT_SD;
  tn20_out(NOR_CMD, 2);
  int force_a = 0;
  for (unsigned off = 0; off < HALF_SLOT; off += 512) {
    if (!nor_read(backup + off, 512)) {
      nor_stop();
      return force_a ? BOOT_UART : BOOT_SD;
    }
    if (!force_a && (tn20_in(0x3fd) & 1)) {
      unsigned c = tn20_in(0x3f8);
      if (c == 'U' || c == 'S') {
        nor_stop();
        return c == 'U' ? BOOT_UART : BOOT_SD;
      }
      if (c == 'A') force_a = 1;
    }
  }
  int complete = !force_a && nor_read(stage, 16) && pair_header(stage) &&
                 nor_read(stage + 16, image_word(stage + 8));
  nor_stop();
  if (complete && image_ok(stage, 16 + image_word(stage + 8))) return BOOT_B;
  if (pair_header(backup)) {
    unsigned size = 16 + image_word(backup + 8);
    if (image_ok(backup, size)) {
      memcpy(stage, backup, size);
      return BOOT_A;
    }
  }
  return force_a ? BOOT_UART : BOOT_SD;
}
