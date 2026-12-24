// SPDX-License-Identifier: GPL-3.0-only
// Test-only block source. No SPI access. FAT32 at MBR p2, one sector/cluster.
#include "tn20.h"
#include "string.h"
#define XILIAN32_SD_H
static int sd_init(void) { return 0; }
static void sd_release(void) {}

static void store32(uint8_t *p, uint32_t n) {
  for (unsigned i = 0; i < 4; ++i) {
    *p++ = (uint8_t)n;
    n >>= 8;
  }
}

static int sd_read_block(uint32_t lba, uint8_t *p) {
  memset(p, 0, 512);
  if (!lba || lba == 2048) {
    p[510] = 0x55;
    p[511] = 0xaa;
  }
  switch (lba) {
    case 0:
      p[466] = 0x0c;
      store32(p + 470, 2048);
      store32(p + 474, 70000);
      break;
    case 2048:
      p[0] = 0xeb;
      p[12] = 2;
      p[13] = 1;
      p[14] = 32;
      p[16] = 1;
      store32(p + 32, 70000);
      store32(p + 36, 550);
      store32(p + 44, 2);
      memcpy(p + 82, "FAT32   ", 8);
      break;
    case 2080:
      store32(p + 8, 0x0fffffff);
      store32(p + 12, 9);
      store32(p + 36, 0x0fffffff);
      break;
    case 2630:
      memcpy(p, "MESSAGE TXT", 11);
      p[26] = 3;
      store32(p + 28, 524);
      memcpy(p + 32, "EMPTY   TXT", 11);
      memcpy(p + 64, "BROKEN  TXT", 11);
      p[64 + 26] = 4;
      store32(p + 64 + 28, 1);
      break;
    case 2631:
      memset(p, 'A', 511);
      p[511] = 13;
      break;
    case 2637:
      memcpy(p, "\nxos> \033hello", 12);
      break;
    default:
      return 1;
  }
  return 0;
}
#include "../kernel/fs.c"
