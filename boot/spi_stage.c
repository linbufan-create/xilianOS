// SPDX-License-Identifier: GPL-3.0-only
// Standalone first stage in configuration pROM. Never writes either medium.
#define XOS_STAGE1
#include "../kernel/fs.c"
#include "load_sd.h"
#include "spi_image.h"

int main(void) {
  uint8_t *stage = (uint8_t *)0x40000;
  tn20_puts("XOS SPI BOOT 400000\r\n");
  if (load_spi(stage)) {
    tn20_puts("SPI XOS1 CRC OK bytes=");
    number(image_word(stage + 8));
    tn20_puts("\r\n");
  } else {
    tn20_puts("SPI unavailable or invalid\r\n");
    if (!load_sd()) return 0;
  }
  // Both media use the same checked staging buffer and handoff trampoline.
  start_sd();
  return 1;
}
