// SPDX-License-Identifier: GPL-3.0-only
// Pair boot is opt-in. The larger single-image and SD-only builds are separate.
#define XOS_STAGE1
#include "../kernel/fs.c"
#include "load_sd.h"
#include "pair_image.h"

int main(void) {
  uint8_t *stage = (uint8_t *)0x40000;
  tn20_puts("XOS SPI PAIR [A] recovery [S] SD [U] UART\r\n");
  enum boot_source src = load_pair(stage);
  if (src == BOOT_UART) return 0;
  if (src == BOOT_SD) {
    if (!load_sd()) return 0;
  } else {
    tn20_puts(src == BOOT_B ? "SPI B " : "SPI A ");
    tn20_puts("XOS1 CRC OK bytes=");
    number(image_word(stage + 8));
    tn20_puts("\r\n");
  }
  start_sd();
  return 1;
}
