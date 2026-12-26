// SPDX-License-Identifier: GPL-3.0-only
#ifndef XOS_FS_H
#define XOS_FS_H
#include <stdint.h>
enum action { PROBE, LIST, SHOW };
void fs_command(enum action op, const char *path);
int fs_read_image(const char *path, uint8_t *buf, uint32_t limit, uint32_t *size);
int fs_open(const char *path);
int fs_read(unsigned fd, void *buf, unsigned count);
int fs_active(unsigned fd);
int fs_close(unsigned fd);
void fs_cleanup(void);
#endif
