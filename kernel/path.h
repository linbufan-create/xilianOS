// SPDX-License-Identifier: GPL-3.0-only
// Foreground shell and one guest have distinct working directories.
#ifndef XOS_PATH_H
#define XOS_PATH_H

// A full 255-byte guest name plus the implicit "/sd/" and NUL must fit.
enum { XOS_PATH_INPUT = 256, XOS_PATH_MAX = XOS_PATH_INPUT + 4 };
extern char shell_cwd[XOS_PATH_MAX];

unsigned path_size(const char *s);
int path_resolve(const char *cwd, const char *name, char *out);
int path_cd(char *cwd, const char *name);
int path_rename(const char *cwd, const char *from, const char *to);
int path_renameat(const char *src_base, const char *from, const char *dst_base, const char *to);
int path_rmdir(const char *cwd, const char *name, const char *path, const char *suspended);

#endif
