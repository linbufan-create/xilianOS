// SPDX-License-Identifier: GPL-3.0-only
// Command 3 reads only slot C, 0x440000..0x45ffff. No address is supplied by software.
#ifndef XOS_HD_SLOT_H
#define XOS_HD_SLOT_H
#include "spi.h"
#include "image.h"
#include "hd_packed.h"

#ifdef XOS_HOST_TEST
static uint8_t image[] = {  // Allow fault injection into the host reference.
#else
static const uint8_t image[] = {
#endif
#include "../build/slot_c.inc"
};
_Static_assert(sizeof image <= HALF_SLOT, "Slot C exceeds 128 KiB");

enum hd_slot_status { HD_BAD, HD_EMPTY, HD_MATCH };

static int hd_reference_ok(void) {
  // Validate both layers before even probing the device. The XL33 guest
  // and its embedded reference are below 0x40000.
#ifdef XOS_HOST_TEST
  static uint8_t stage[XOS_MAX_KERNEL + 16];
#else
  uint8_t *stage = (uint8_t *)0x40000;
#endif
  return (image_ok(image, sizeof image) || hd_expand(image, sizeof image, stage)) &&
         nor_id() == 0x0b4017;
}

static enum hd_slot_status inspect_hd(void) {
  uint8_t buf[256];
  int blank = 1, match = 1;
  tn20_out(NOR_CMD, 3);
  for (unsigned off = 0; off < HALF_SLOT; off += sizeof buf) {
    if (!nor_read(buf, sizeof buf)) {
      nor_stop();
      return HD_BAD;
    }
    for (unsigned i = 0; i < sizeof buf; ++i) {
      uint8_t expected = off + i < sizeof image ? image[off + i] : 255;
      if (buf[i] != 255) blank = 0;
      if (buf[i] != expected) match = 0;
    }
  }
  nor_stop();
  return blank ? HD_EMPTY : match ? HD_MATCH : HD_BAD;
}
#endif
