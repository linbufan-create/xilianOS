// SPDX-License-Identifier: GPL-3.0-only
#ifndef XOS_FILEABI_H
#define XOS_FILEABI_H
#include <stdint.h>

#define XOS_O_DIRECTORY 0x10000u
#define XOS_DT_DIR 4u
#define XOS_DT_REG 8u

// Fixed XilianOS records, independent of FatFs configuration.
struct xos_stat {
  uint32_t size;
  uint32_t type;
};

struct xos_dirent {
  uint32_t type;
  char name[256];
};
#endif
