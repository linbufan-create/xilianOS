// SPDX-License-Identifier: GPL-3.0-only
// Read the fixed header first. No length derived from flash is used unchecked.
#include "spi.h"
static int load_spi(uint8_t *stage) {
  int ok = 0;
  if (nor_id() != 0x0b4017) return 0;
  tn20_out(NOR_CMD, 2);
  if (nor_read(stage, 16) && image_word(stage) == 0x31534f58 &&
      image_word(stage + 4) == 0x2000) {
    unsigned n = image_word(stage + 8);
    if (n && n <= XOS_MAX_KERNEL && n <= NOR_SIZE - 16)
      ok = nor_read(stage + 16, n);
  }
  nor_stop();
  return ok && image_ok(stage, image_word(stage + 8) + 16);
}
