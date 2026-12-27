// SPDX-License-Identifier: GPL-3.0-only
#pragma once
#ifndef XOS_PACMAN
#include "../../../../libc/include/sys/stat.h"
#else
#include <sys/types.h>
#include <time.h>

#define S_IFMT  0170000u
#define S_IFCHR 0020000u
#define S_IFDIR 0040000u
#define S_IFREG 0100000u
#define S_IFLNK 0120000u
#define S_IWUSR 0000200u
#define S_ISCHR(m) (((m) & S_IFMT) == S_IFCHR)
#define S_ISDIR(m) (((m) & S_IFMT) == S_IFDIR)
#define S_ISREG(m) (((m) & S_IFMT) == S_IFREG)
#define S_ISLNK(m) (((m) & S_IFMT) == S_IFLNK)

// Linux i386 stat64. Its original 32-bit inode slot is retained for ABI layout.
struct stat {
  uint64_t st_dev;
  uint32_t pad1, ino32;
  mode_t st_mode;
  uint32_t st_nlink;
  uid_t st_uid;
  gid_t st_gid;
  uint64_t st_rdev;
  uint32_t pad2;
  int64_t st_size;
  uint32_t st_blksize;
  uint64_t st_blocks;
  time_t st_atime;
  uint32_t st_atime_nsec;
  time_t st_mtime;
  uint32_t st_mtime_nsec;
  time_t st_ctime;
  uint32_t st_ctime_nsec;
  ino_t st_ino;
};
int mkdir(const char *, mode_t);
int stat(const char *, struct stat *);
int lstat(const char *, struct stat *);
int fstat(int, struct stat *);
#endif
