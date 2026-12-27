// SPDX-License-Identifier: GPL-3.0-only
// One-time provision of blank B. Reject the original full-slot installer.
#include "tn20.h"
#include "pair_slot.h"
#include "spi_program.h"

int main(void) {
  if (nor_id() != 0x0b4017 || tn20_in(NOR_DATA) != 0xb1 || !pair_references_ok() ||
      (status() & 3) != 0) {
    tn20_puts("Upper installer preflight failed\r\n");
    return 1;
  }
  tn20_puts("Checking recovery A and blank B\r\n");
  if (inspect_pair() != BLANK_B) {
    tn20_puts("Pair mismatch or B occupied, stopped\r\n");
    return 1;
  }
  tn20_puts("Programming B at 420000\r\n");
  for (unsigned pos = 0; pos < sizeof image; pos += 256) {
    if (!program_page(pos)) {
      tn20_puts("Page failed\r\n");
      return 1;
    }
    if (!(pos & 4095)) tn20_putc('.');
  }
  tn20_puts("\r\nReading back both halves\r\n");
  if (inspect_pair() != MATCH_B) {
    tn20_puts("Readback failed\r\n");
    return 1;
  }
  tn20_puts("PAIR INSTALL MATCH 262144\r\n");
  return 0;
}
