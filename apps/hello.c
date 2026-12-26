// SPDX-License-Identifier: GPL-3.0-only
#include "xos.h"

// Deliberately change both objects. Each launch must restore data and BSS.
static volatile unsigned initialized = 0x584f5331u;
static volatile unsigned runs;

int xos_main(int argc, const char *const argv[], const struct xos_api *os) {
  if (os->version != XOS_ABI_VERSION || argc < 1 || !argv[0] || argv[argc]) return 1;
  if (initialized != 0x584f5331u || runs) return 2;
  initialized = 0;
  ++runs;
  os->puts("Hello from ELF32");
  for (int i = 1; i < argc; ++i) {
    os->puts(" ");
    os->puts(argv[i]);
  }
  os->puts("\r\n");
  return 0;
}
