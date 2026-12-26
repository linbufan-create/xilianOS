// SPDX-License-Identifier: GPL-3.0-only
// Read-only pROM bootstrap. On any error return through the XL33 serial ROM.
#define XOS_STAGE1
#include "../kernel/fs.c"
#include "image.h"

static const uint8_t handoff[] = {
#include "../build/handoff.inc"
};

int main(void) {
  uint8_t *stage = (uint8_t *)0x40000;
  FIL file;
  UINT got = 0;
  tn20_puts("XOS SD BOOT\r\n");
  if (!mount_card(0) || f_open(&file, "/XOSBOOT.BIN", FA_READ) != FR_OK) {
    tn20_puts("No XOSBOOT.BIN\r\n");
    return 0;
  }
  unsigned size = f_size(&file);
  budget = 1536;
  int ok = size <= XOS_MAX_KERNEL + 16 && f_read(&file, stage, size, &got) == FR_OK;
  f_close(&file);
  if (!ok || got != size || !image_ok(stage, size)) {
    tn20_puts("Bad XOS1 image\r\n");
    return 0;
  }
  tn20_puts("XOS1 CRC OK bytes=");
  number(size - 16);
  tn20_puts("\r\n");
  memcpy((void *)0x80000, handoff, sizeof handoff);
  ((void (*)(void))0x80000)();
  return 1;
}
