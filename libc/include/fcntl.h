// SPDX-License-Identifier: GPL-3.0-only
#ifndef XLC_FCNTL_H
#define XLC_FCNTL_H
#define O_RDONLY 0
#define O_WRONLY 1
#define O_RDWR 2
#define O_DIRECTORY 0x10000
int open(const char *, int, ...);
#endif
