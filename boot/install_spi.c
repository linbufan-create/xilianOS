// SPDX-License-Identifier: GPL-3.0-only
// One-shot UART guest for a freshly configured SRAM installer. No erase.
// The hardware fixes all address bits and saturates at the slot boundary.
#include "tn20.h"
#include "spi.h"
#include "image.h"

static const uint8_t image[] = {
#include "../build/kernel.inc"
};

static int wait_port(unsigned expected) {
  for (unsigned i = 0; i < 1024; ++i)
    if (tn20_in(NOR_CMD) == expected) return 1;
  return 0;
}

static int status(void) {
  tn20_out(NOR_CMD, 0x11);
  if (!wait_port(0xa3)) return -1;
  return tn20_in(NOR_DATA);
}

static int check_slot(int blank) {
  uint8_t *buf = (uint8_t *)0x40000;
  tn20_out(NOR_CMD, 2);
  int ok = nor_read(buf, NOR_SIZE);
  nor_stop();
  if (!ok) return 0;
  for (unsigned i = 0; i < NOR_SIZE; ++i) {
    int expected = !blank && i < sizeof image ? image[i] : 255;
    if (buf[i] != expected) return 0;
  }
  return 1;
}

static int program_page(unsigned pos) {
  tn20_out(NOR_CMD, 0x10);
  if (!wait_port(0xa0) || (status() & 3) != 2) return 0;
  tn20_out(NOR_CMD, 0x12);
  for (unsigned i = pos; i < pos + 256; ++i) {
    if (!wait_port(0xb3)) return 0;
    tn20_out(NOR_DATA, i < sizeof image ? image[i] : 255);
  }
  if (!wait_port(0xa0)) return 0;
  for (unsigned i = 0; i < 4096; ++i) {
    int s = status();
    if (s < 0) return 0;
    if (!(s & 1)) return !(s & 2);
  }
  return 0;
}

int main(void) {
  if (sizeof image > NOR_SIZE || !image_ok(image, sizeof image) ||
      nor_id() != 0x0b4017 || (status() & 3) != 0) {
    tn20_puts("Installer preflight failed\r\n");
    return 1;
  }
  tn20_puts("Checking blank slot\r\n");
  if (!check_slot(1)) {
    tn20_puts("Cannot confirm erased slot, stopped\r\n");
    return 1;
  }
  tn20_puts("Programming blank slot\r\n");
  for (unsigned pos = 0; pos < sizeof image; pos += 256) {
    if (!program_page(pos)) {
      tn20_puts("Page failed\r\n");
      return 1;
    }
    if (!(pos & 4095)) tn20_putc('.');
  }
  tn20_puts("\r\nReading back slot\r\n");
  if (!check_slot(0)) {
    tn20_puts("Readback failed\r\n");
    return 1;
  }
  tn20_puts("INSTALL MATCH 262144\r\n");
  return 0;
}
