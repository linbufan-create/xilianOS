// SPDX-License-Identifier: GPL-3.0-only
#ifndef XOS_FS_H
#define XOS_FS_H
#include <stdint.h>
#include "../apps/fileabi.h"
enum action { PROBE, LIST, SHOW };
void fs_sdboot(void);
void fs_command(enum action op, const char *path);
int fs_read_image(const char *path, const uint8_t **image, uint32_t *size);
int fs_open(const char *path, unsigned flags);
int fs_write(unsigned fd, const void *buf, unsigned count);
int fs_mkdir(const char *path);
int fs_remove(const char *path, int directory);
int fs_rename(const char *from, const char *to);
// Shell only: scratch storage overlaps the inactive application arena.
int fs_publish(const char *name, const uint8_t *data, unsigned size);
int fs_publish_env(const char *name, const uint8_t *data, unsigned size);
int fs_shell(char *line);
int fs_stat(const char *path, struct xos_stat *st);
int fs_getdents(unsigned fd, struct xos_dirent *ent);
int fs_lseek(unsigned fd, int offset, unsigned whence);
int fs_read(unsigned fd, void *buf, unsigned count);
int fs_active(unsigned fd);
int fs_close(unsigned fd);
void fs_cleanup(void);
#endif
