// SPDX-License-Identifier: GPL-3.0-only
#ifndef XOS_LINUX_FS_H
#define XOS_LINUX_FS_H
#include <stdint.h>

#define LINUX_AT_FDCWD ((unsigned)-100)

void linux_fd_begin(void);
void linux_fds_fork(void);
void linux_fds_resume(void);
void linux_fs_exec(void);
int linux_umask(unsigned mask);
int linux_mkdir(const char *path, unsigned mode);
int linux_chmod(const char *path, unsigned fd, unsigned mode);
int linux_resolve(unsigned fd);
int linux_path_base(unsigned dirfd, const char *name, const char *cwd, const char **base);
int linux_fchdir(unsigned fd, char *cwd);
int linux_open(const char *path, unsigned flags, unsigned mode);
int linux_close(unsigned fd);
int linux_dup(unsigned oldfd, unsigned newfd, unsigned flags, unsigned nr);
int linux_fcntl(unsigned fd, unsigned cmd, unsigned arg);
int linux_seek(unsigned fd, int offset, unsigned whence);
int linux_positioned(unsigned fd, int write, void *buf, unsigned n, unsigned lo, unsigned hi);
int linux_access(const char *path, unsigned fd, unsigned mode);
int linux_stat(const char *path, unsigned fd, void *buf, int wide);
int linux_dents(unsigned fd, void *buf, unsigned count, int wide);
#endif
