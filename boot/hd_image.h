// SPDX-License-Identifier: GPL-3.0-only
// Reader command 2 streams A then B. Command 3 starts at the separate
// 0x440000 desktop slot. Only C can store a compressed XOS1 image.
#include "spi.h"
#include "hd_packed.h"
#include <string.h>

enum hd_source { HD_C, HD_B, HD_A, HD_SD, HD_UART };

static int hd_header(const uint8_t *p) {
  unsigned n = image_word(p + 8);
  return image_word(p) == 0x31534f58 && image_word(p + 4) == 0x2000 &&
         n && n <= HALF_SLOT - 16 && n <= XOS_MAX_KERNEL;
}

// Consume one candidate at the current stream position and close the reader.
static int hd_candidate(uint8_t *stage, int desktop) {
  // C's input at 0xa0000 stays clear of its output and the saved A image.
  uint8_t *src = desktop ? stage + NOR_SIZE + HALF_SLOT : stage;
  int ok = nor_read(src, 16);
  int packed = ok && desktop && hd_packed_header(src);
  if (ok && (packed || hd_header(src))) {
    unsigned n = image_word(src + 8);
    if (!packed && desktop) memcpy(stage, src, 16);
    if (!packed) src = stage;
    ok = nor_read(src + 16, n);
  } else ok = 0;
  nor_stop();
  if (!ok) return 0;
  unsigned size = 16 + image_word(src + 8);
  return packed ? hd_expand(src, size, stage) : image_ok(stage, size);
}

static enum hd_source load_hd(uint8_t *stage) {
  // A bad C can fill the entire 192 KiB output before its inner CRC fails.
  // Keep A at 0x80000 until selection ends, then reuse it for handoff code.
  uint8_t *backup = stage + NOR_SIZE;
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
  if (force == 'B' && have_a) return hd_candidate(stage, 0) ? HD_B : HD_UART;
  nor_stop();
  if (force && !have_a) return HD_UART;
  if (!force) {
    tn20_out(NOR_CMD,3);
    if (hd_candidate(stage, 1)) return HD_C;
    // Command 2 always restarts at A. Keep a complete backup intact while
    // advancing to B. Retry a short A read into the backup itself.
    tn20_out(NOR_CMD,2);
    if (nor_read(have_a ? stage : backup, HALF_SLOT)) {
      have_a = 1;
      if (hd_candidate(stage, 0)) return HD_B;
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
