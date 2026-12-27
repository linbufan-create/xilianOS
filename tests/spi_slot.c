// SPDX-License-Identifier: GPL-3.0-only
// UART guest. Verify the ID, scan every slot byte and compare a populated
// slot against the exact packed kernel. Never send write commands.
#include "tn20.h"
#include "../boot/spi.h"
#include "../boot/image.h"
static const uint8_t image[] = {
#include "../build/kernel.inc"
};

static void hex(unsigned value) {
  static const char digits[] = "0123456789ABCDEF";
  for (int shift = 28; shift >= 0; shift -= 4)
    tn20_putc(digits[(value >> shift) & 15]);
  tn20_puts("\r\n");
}

int main(void) {
  unsigned id = nor_id();
  tn20_puts("JEDEC ");
  hex(id);
  if (id != 0x0b4017 || !image_ok(image, sizeof image)) return 1;
  uint8_t *buf = (uint8_t *)0x40000;
  tn20_out(NOR_CMD, 2);
  int ok = nor_read(buf, NOR_SIZE);
  nor_stop();
  if (!ok) return 1;
  unsigned first = NOR_SIZE, mismatch = NOR_SIZE;
  for (unsigned i = 0; i < NOR_SIZE; ++i) {
    if (buf[i] != 255 && first == NOR_SIZE) first = i;
    unsigned expect = i < sizeof image ? image[i] : 255;
    if (buf[i] != expect && mismatch == NOR_SIZE) mismatch = i;
  }
  if (first == NOR_SIZE) tn20_puts("SPI SLOT EMPTY 262144\r\n");
  else if (mismatch == NOR_SIZE) tn20_puts("SPI SLOT MATCH 262144\r\n");
  else {
    tn20_puts("First occupied offset ");
    hex(first);
    tn20_puts("First mismatch offset ");
    hex(mismatch);
    tn20_puts("Header ");
    hex(image_word(buf));
    return 1;
  }
  return 0;
}
