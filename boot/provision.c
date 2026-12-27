// SPDX-License-Identifier: GPL-3.0-only
// Temporary serial guest. Never erase or replace an installed kernel.
#ifndef XOS_FILENAME
#define XOS_FILENAME "XOSBOOT.BIN"
#endif
#define XOS_UART_ONLY
#include "../kernel/fs.c"
#include "image.h"
static const uint8_t image[] = {
#include "../build/kernel.inc"
};

int main(void) {
  if (!image_ok(image, sizeof image)) {
    tn20_puts("Bad local XOS1 image\r\n");
    return 1;
  }
  tn20_puts("Creating " XOS_FILENAME "\r\n");
  int rc = fs_publish(XOS_FILENAME, image, sizeof image);
  if (rc) {
    if (rc == -17) tn20_puts(XOS_FILENAME " already exists\r\n");
    else if (rc == -84) tn20_puts("SD commit uncertain. Check card before retry\r\n");
    else tn20_puts("SD preflight failed\r\n");
    return 1;
  }
  tn20_puts(XOS_FILENAME " VERIFIED\r\n");
  return 0;
}
