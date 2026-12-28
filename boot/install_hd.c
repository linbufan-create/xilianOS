// SPDX-License-Identifier: GPL-3.0-only
// One-shot XL33 guest for the slot C SRAM installer. Never erase or resume.
#include "tn20.h"
#include "hd_slot.h"
#include "spi_program.h"

static int installer_idle(void) {
  nor_stop();
  return tn20_in(NOR_CMD) == 0xa0 && tn20_in(NOR_DATA) == 0xb4 && (status() & 3) == 0;
}

int main(void) {
  if (!hd_reference_ok() || !installer_idle()) {
    tn20_puts("HD installer preflight failed\r\n");
    return 1;
  }
  tn20_puts("Checking blank C at 440000\r\n");
  if (inspect_hd() != HD_EMPTY || !installer_idle()) {
    tn20_puts("HD C not confirmed empty and idle, stopped\r\n");
    return 1;
  }
  tn20_puts("Programming C\r\n");
  for (unsigned pos = 0; pos < sizeof image; pos += 256) {
    if (!program_page(pos)) {
      tn20_puts("HD C page failed\r\n");
      return 1;
    }
    if (!(pos & 4095)) tn20_putc('.');
  }
  tn20_puts("\r\nReading back C\r\n");
  if (inspect_hd() != HD_MATCH || !installer_idle()) {
    tn20_puts("HD C readback failed\r\n");
    return 1;
  }
  tn20_puts("HD INSTALL MATCH 131072\r\n");
  return 0;
}
