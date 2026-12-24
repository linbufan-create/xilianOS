// SPDX-License-Identifier: GPL-3.0-only
#ifndef XOS_FS_H
#define XOS_FS_H
enum action { PROBE, LIST, SHOW };
void fs_command(enum action op, const char *path);
#endif
