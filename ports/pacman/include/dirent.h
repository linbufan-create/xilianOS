// SPDX-License-Identifier: GPL-3.0-only
#pragma once
#ifndef XOS_PACMAN
#include "../../../libc/include/dirent.h"
#else
#include <sys/types.h>

#define DT_UNKNOWN 0
#define DT_CHR 2
#define DT_DIR 4
#define DT_REG 8
#define DT_LNK 10

struct dirent {
  ino_t d_ino;
  int64_t d_off;
  uint16_t d_reclen;
  uint8_t d_type;
  char d_name[256];
};
typedef struct pm_directory DIR;
DIR *opendir(const char *);
struct dirent *readdir(DIR *);
int dirfd(DIR *);
void rewinddir(DIR *);
int closedir(DIR *);
#endif
