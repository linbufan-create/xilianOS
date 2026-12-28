// SPDX-License-Identifier: GPL-3.0-only
#include "internal.h"
#include <dirent.h>
#include <errno.h>
#include <fcntl.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <sys/ioctl.h>

static int result(int rc) {
  if (rc >= 0) return rc;
  errno = -rc;
  return -1;
}
int open(const char *path, int flags, ...) {
#ifdef XLC_LINUX_FS
  if (flags & O_CREAT) {
    va_list args;
    va_start(args, flags);
    unsigned mode = va_arg(args, unsigned);
    va_end(args);
    return result(xos_call(xlc_api, XOS_OPEN, (uintptr_t)path, flags, mode));
  }
#endif
  return result(xos_open(xlc_api, path, flags));
}
int ioctl(int fd, unsigned request, void *arg) {
  return result(xos_ioctl(xlc_api, fd, request, arg));
}
int close(int fd) {
  return result(xos_close(xlc_api, fd));
}
ssize_t read(int fd, void *buf, size_t n) {
  return result(xos_read(xlc_api, fd, buf, n));
}
ssize_t write(int fd, const void *buf, size_t n) {
  return result(xos_write(xlc_api, fd, buf, n));
}
off_t lseek(int fd, off_t offset, int whence) {
  return result(xos_lseek(xlc_api, fd, offset, whence));
}

int mkdir(const char *path, unsigned mode) {
  return result(xos_mkdir(xlc_api, path, mode));
}
#ifdef XLC_LINUX_FS
int rename(const char *oldpath, const char *newpath) {
  return result(xos_call(xlc_api, 38, (uintptr_t)oldpath, (uintptr_t)newpath, 0));
}
#endif
int unlink(const char *path) {
  return result(xos_unlink(xlc_api, path));
}
int rmdir(const char *path) {
  return result(xos_rmdir(xlc_api, path));
}

// Linux guests need Linux stat and variable-length directory records.
#ifndef XLC_LINUX_FS
int stat(const char *path, struct stat *st) {
  struct xos_stat info;
  if (!st) return result(-EFAULT);
  if (result(xos_stat(xlc_api, path, &info)) < 0) return -1;
  st->st_size = info.size;
  st->st_mode = info.type == XOS_DT_DIR ? (S_IFDIR | 0555) : (S_IFREG | 0444);
  if (info.type == XOS_DT_CHR) st->st_mode = S_IFCHR | (info.size ? 0666 : 0222);
  if (xos_ram_path(path)) st->st_mode |= 0222;
  return 0;
}

struct xlc_directory {
  int fd;
  struct dirent entry;
};

DIR *opendir(const char *path) {
  int fd = open(path, O_DIRECTORY);
  if (fd < 0) return NULL;
  DIR *d = malloc(sizeof *d);
  if (d) d->fd = fd;
  else close(fd);
  return d;
}
struct dirent *readdir(DIR *d) {
  struct xos_dirent ent;
  int rc = result(xos_getdents(xlc_api, d->fd, &ent));
  if (rc <= 0) return NULL;
  d->entry.d_type = ent.type;
  strcpy(d->entry.d_name, ent.name);
  return &d->entry;
}
int closedir(DIR *d) {
  int rc = close(d->fd);
  free(d);
  return rc;
}
#endif
