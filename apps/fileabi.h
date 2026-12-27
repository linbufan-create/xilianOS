// SPDX-License-Identifier: GPL-3.0-only
#ifndef XOS_FILEABI_H
#define XOS_FILEABI_H
#include <stdint.h>

#define XOS_O_WRONLY 1u
#define XOS_O_RDWR 2u
#define XOS_O_CREAT 64u
#define XOS_O_EXCL 128u
#define XOS_O_TRUNC 512u
#define XOS_O_APPEND 1024u
#define XOS_O_DIRECTORY 0x10000u
#define XOS_DT_CHR 2u
#define XOS_DT_DIR 4u
#define XOS_DT_REG 8u

// Absolute, case-sensitive mount components. Other paths retain FAT semantics.
static inline int xos_ram_path(const char *p) {
  return p[0] == '/' && p[1] == 'r' && p[2] == 'a' && p[3] == 'm' &&
         (!p[4] || p[4] == '/');
}

static inline int xos_dev_path(const char *p) {
  return p[0] == '/' && p[1] == 'd' && p[2] == 'e' && p[3] == 'v' &&
         (!p[4] || p[4] == '/');
}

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
