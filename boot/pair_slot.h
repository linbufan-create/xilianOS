// SPDX-License-Identifier: GPL-3.0-only
// UART probe and installer share the same two immutable reference files.
// Leave room for both files in the guest itself. Probe storage starts at 1 MiB.
#include "spi.h"
#include "image.h"
#include <string.h>

static const uint8_t recovery[] = {
#include "../build/recovery.inc"
};
static const uint8_t image[] = {
#include "../build/kernel.inc"
};
enum pair_status { MISMATCH, BLANK_B, MATCH_B };
_Static_assert(sizeof recovery <= HALF_SLOT && sizeof image <= HALF_SLOT, "Oversized XOS1");

static int pair_references_ok(void) {
  return image_ok(recovery, sizeof recovery) && image_ok(image, sizeof image);
}

static int erased(const uint8_t *p, unsigned count) {
  for (unsigned i = 0; i < count; ++i)
    if (p[i] != 255) return 0;
  return 1;
}

static enum pair_status pair_contents(const uint8_t *buf) {
  if (memcmp(buf, recovery, sizeof recovery) ||
      !erased(buf + sizeof recovery, HALF_SLOT - sizeof recovery)) return MISMATCH;
  buf += HALF_SLOT;
  if (erased(buf, HALF_SLOT)) return BLANK_B;
  if (memcmp(buf, image, sizeof image) || !erased(buf + sizeof image, HALF_SLOT - sizeof image))
    return MISMATCH;
  return MATCH_B;
}

static enum pair_status inspect_pair(void) {
#ifdef XOS_HOST_TEST
  static uint8_t buf[NOR_SIZE];
#else
  uint8_t *buf = (uint8_t *)0x100000;
#endif
  tn20_out(NOR_CMD, 2);
  int ok = nor_read(buf, NOR_SIZE);
  nor_stop();
  return ok ? pair_contents(buf) : MISMATCH;
}
