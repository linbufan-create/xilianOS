// SPDX-License-Identifier: GPL-3.0-only
#ifndef XLC_DIRENT_H
#define XLC_DIRENT_H
#include <stddef.h>
#define DT_CHR 2
#define DT_DIR 4
#define DT_REG 8
struct dirent {
  unsigned d_type;
  char d_name[256];
};
typedef struct xlc_directory DIR;
DIR *opendir(const char *);
struct dirent *readdir(DIR *);
int closedir(DIR *);
#endif
