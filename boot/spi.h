// SPDX-License-Identifier: GPL-3.0-only
// Read-only 0x400000..0x43ffff slot in the board's 8 MiB SPI NOR.
#ifndef XOS_SPI_H
#define XOS_SPI_H
#include <stdint.h>
enum { NOR_CMD = 0x9c, NOR_DATA = 0x9d, NOR_SIZE = 0x40000, HALF_SLOT = NOR_SIZE / 2 };

static void nor_stop(void) { tn20_out(NOR_CMD, 0); }

static int nor_byte(void) {
  for (unsigned i = 0; i < 1024; ++i) {
    unsigned s = tn20_in(NOR_CMD);
    if (s == 0xa3) return tn20_in(NOR_DATA);
    if (s != 0xa2) break;
  }
  return -1;
}

static unsigned nor_id(void) {
  nor_stop();
  if (tn20_in(NOR_CMD) != 0xa0) return 0;
  tn20_out(NOR_CMD, 1);
  unsigned id = 0;
  for (unsigned i = 0; i < 3; ++i) {
    int v = nor_byte();
    if (v < 0) { nor_stop(); return 0; }
    id = (id << 8) | (unsigned)v;
  }
  nor_stop();
  return id;
}

static int nor_read(uint8_t *dst, unsigned count) {
  for (unsigned i = 0; i < count; ++i) {
    int v = nor_byte();
    if (v < 0) return 0;
    dst[i] = (uint8_t)v;
  }
  return 1;
}
#endif
