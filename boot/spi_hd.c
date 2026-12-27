// SPDX-License-Identifier: GPL-3.0-only
// Opt-in desktop slot C with pair, SD and ROM recovery. No media writes.
#define XOS_STAGE1
#define XOS_HD_BOOT
#include "../kernel/fs.c"
#include "load_sd.h"
#include "hd_image.h"

int main(void) {
  uint8_t *stage = (uint8_t *)0x40000;
  tn20_puts("XOS SPI PAIR [A] recovery [B] desktop [S] SD [U] UART default C\r\n");
  enum hd_source src = load_hd(stage);
  if (src == HD_UART) return 0;
  if (src == HD_SD) {
    if (!load_sd_hd()) return 0;
  } else {
    tn20_puts(src == HD_C ? "SPI C " : src == HD_B ? "SPI B " : "SPI A ");
    tn20_puts("XOS1 CRC OK bytes=");
    number(image_word(stage + 8));
    tn20_puts("\r\n");
  }
  start_sd();
  return 1;
}
