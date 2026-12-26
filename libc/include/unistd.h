// SPDX-License-Identifier: GPL-3.0-only
#ifndef XLC_UNISTD_H
#define XLC_UNISTD_H
#include <stddef.h>
typedef int off_t;
typedef int ssize_t;
#define STDIN_FILENO 0
#define STDOUT_FILENO 1
#define STDERR_FILENO 2
#define SEEK_SET 0
#define SEEK_CUR 1
#define SEEK_END 2
int rmdir(const char *);
int unlink(const char *);
int close(int);
ssize_t read(int, void *, size_t);
ssize_t write(int, const void *, size_t);
off_t lseek(int, off_t, int);
#endif
