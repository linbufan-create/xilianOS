// SPDX-License-Identifier: GPL-3.0-only
// XilianOS enters through xos_main. Freestanding main follows the i386 C ABI.
#include "internal.h"
#include <stdlib.h>

const struct xos_api *xlc_api;
int errno;
extern int main(int, char **);

int xos_main(int argc, const char *const argv[], const struct xos_api *api) {
  xlc_api = api;
  return main(argc, (char **)argv);
}

_Noreturn void exit(int code) {
  xos_exit(xlc_api, code);
}
