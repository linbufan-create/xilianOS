// SPDX-License-Identifier: GPL-3.0-only
#ifndef XLC_STAT_H
#define XLC_STAT_H
#include <stdint.h>
#define S_IFCHR 0020000u
#define S_ISCHR(m) (((m) & 0170000u) == S_IFCHR)
#define S_IFDIR 0040000u
#define S_IFREG 0100000u
#define S_ISDIR(m) (((m) & 0170000u) == S_IFDIR)
#define S_ISREG(m) (((m) & 0170000u) == S_IFREG)
struct stat {
  uint32_t st_size;
  unsigned st_mode;
};
int mkdir(const char *, unsigned);
int stat(const char *, struct stat *);
#endif
