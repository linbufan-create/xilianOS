// SPDX-License-Identifier: GPL-3.0-only
// Reader command 2 streams A then B. Command 3 starts at the separate
// 0x440000 desktop slot. All three images are limited to 128 KiB each.
#include "spi.h"
#include <string.h>

enum hd_source { HD_C, HD_B, HD_A, HD_SD, HD_UART };

static int hd_header(const uint8_t *p) {
  unsigned n = image_word(p + 8);
  return image_word(p) == 0x31534f58 && image_word(p + 4) == 0x2000 &&
         n && n <= HALF_SLOT - 16 && n <= XOS_MAX_KERNEL;
}

// Consume one candidate at the current stream position and close the reader.
static int hd_candidate(uint8_t *stage) {
  int ok = nor_read(stage,16) && hd_header(stage) &&
           nor_read(stage + 16,image_word(stage + 8));
  nor_stop();
  return ok && image_ok(stage,16 + image_word(stage + 8));
}

static enum hd_source load_hd(uint8_t *stage) {
  // 0x40000..0x5ffff is scratch and handoff, 0x60000..0x7ffff holds A.
  uint8_t *backup = stage + HALF_SLOT;
  if (nor_id() != 0x0b4017) return HD_SD;
  tn20_out(NOR_CMD,2);
  unsigned off = 0, force = 0;
  for (; off < HALF_SLOT; off += 512) {
    if (!nor_read(backup + off,512)) break;
    if (!force && (tn20_in(0x3fd) & 1)) {
      unsigned key = tn20_in(0x3f8);
      if (key == 'U' || key == 'S') {
        nor_stop();
        return key == 'U' ? HD_UART : HD_SD;
      }
      if (key == 'A' || key == 'B') force = key;
    }
  }
  int have_a = off == HALF_SLOT;
  if (force == 'B' && have_a) return hd_candidate(stage) ? HD_B : HD_UART;
  nor_stop();
  if (force && !have_a) return HD_UART;
  if (!force) {
    tn20_out(NOR_CMD,3);
    if (hd_candidate(stage)) return HD_C;
    // Command 2 always restarts at A. Keep a complete backup intact while
    // advancing to B. Retry a short A read into the backup itself.
    tn20_out(NOR_CMD,2);
    if (nor_read(have_a ? stage : backup, HALF_SLOT)) {
      have_a = 1;
      if (hd_candidate(stage)) return HD_B;
    } else nor_stop();
  }
  if (have_a && hd_header(backup)) {
    unsigned size = 16 + image_word(backup + 8);
    if (image_ok(backup,size)) {
      memcpy(stage,backup,size);
      return HD_A;
    }
  }
  return force ? HD_UART : HD_SD;
}
