// SPDX-License-Identifier: GPL-3.0-only
// XilianOS application ABI v1. 32-bit i386 cdecl, normal return to the shell.
#ifndef XOS_APP_H
#define XOS_APP_H
#include <stdint.h>

#define XOS_ABI_VERSION 1u

struct xos_api {
  uint32_t version;
  void (*puts)(const char *text);
  void (*gate)(void);
};

int xos_main(int argc, const char *const argv[], const struct xos_api *os);
#endif
