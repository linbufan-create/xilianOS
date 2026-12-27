// SPDX-License-Identifier: GPL-3.0-only
// Read-only pROM bootstrap. On any error return through the XL33 serial ROM.
#define XOS_STAGE1
#include "../kernel/fs.c"
#include "load_sd.h"

int main(void) {
  if (!load_sd()) return 0;
  start_sd();
  return 1;
}
