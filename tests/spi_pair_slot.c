// SPDX-License-Identifier: GPL-3.0-only
// Read-only XL33 guest. Compare the entire slot including both erased tails.
#include "tn20.h"
#include "../boot/pair_slot.h"

int main(void) {
  if (nor_id() == 0x0b4017 && pair_references_ok()) {
    enum pair_status s = inspect_pair();
    if (s == BLANK_B || s == MATCH_B) {
      tn20_puts(s == BLANK_B ? "PAIR A MATCH B EMPTY\r\n" : "PAIR SLOT MATCH 262144\r\n");
      return 0;
    }
  }
  tn20_puts("Pair mismatch\r\n");
  return 1;
}
