// SPDX-License-Identifier: GPL-3.0-only
#include "xos.h"

int xos_main(int argc, const char *const argv[], const struct xos_api *os) {
  os->puts("status test");
  return argc == 2 && argv[1][0] == '7' ? -7 : 9;
}
