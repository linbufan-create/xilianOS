// SPDX-License-Identifier: GPL-3.0-only
// Flash boot without SD or host. The XL33 ROM verifies this whole stub before
// execution. Check the unpacked XOS1 CRC before overwriting the stub at 0x2000.
#include "tn20.h"
#include "image.h"
#include "unpack.h"
#include <string.h>

static const uint8_t packed[] = {
#include "../build/packed.inc"
};
static const uint8_t handoff[] = {
#include "../build/handoff.inc"
};

int main(void) {
  uint8_t *stage = (uint8_t *)0x40000;
  tn20_puts("XOS EMBEDDED BOOT\r\n");
  unsigned size = unpack(packed, sizeof packed, stage, XOS_MAX_KERNEL + 16);
  if (!image_ok(stage, size)) {
    tn20_puts("Bad embedded XOS1 image\r\n");
    return 0;
  }
  tn20_puts("Embedded XOS1 CRC OK\r\n");
  memcpy((void *)0x80000, handoff, sizeof handoff);
  ((void (*)(void))0x80000)();
  return 1;
}
