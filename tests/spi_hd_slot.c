// SPDX-License-Identifier: GPL-3.0-only
// Read-only XL33 probe, usable with either the normal reader or the C installer.
#include "tn20.h"
#include "../boot/hd_slot.h"

int main(void) {
  if (hd_reference_ok()) {
    enum hd_slot_status result = inspect_hd();
    if (result == HD_EMPTY || result == HD_MATCH) {
      tn20_puts(result == HD_EMPTY ? "HD C EMPTY 131072\r\n" : "HD C MATCH 131072\r\n");
      return 0;
    }
  }
  tn20_puts("HD C mismatch\r\n");
  return 1;
}
