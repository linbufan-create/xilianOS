// SPDX-License-Identifier: GPL-3.0-only
#ifndef XOS_SYSCALL_H
#define XOS_SYSCALL_H
#include "xos.h"
#include "fileabi.h"

enum { XOS_EXIT = 1, XOS_READ = 3, XOS_WRITE = 4, XOS_OPEN = 5,
       XOS_CLOSE = 6, XOS_UNLINK = 10, XOS_LSEEK = 19, XOS_MKDIR = 39,
       XOS_RMDIR = 40, XOS_BRK = 45, XOS_IOCTL = 54, XOS_STAT = 106, XOS_GETDENTS = 141 };

// XOS_INT80 emits CD 80 directly. The default near call works on older cores.
static inline int xos_call(const struct xos_api *os, int nr,
                           unsigned a, unsigned b, unsigned c) {
#ifdef XOS_INT80
  (void)os;
  __asm__ volatile ("int $0x80" : "+a"(nr) : "b"(a), "c"(b), "d"(c) : "cc", "memory");
#else
  __asm__ volatile ("call *%4" : "+a"(nr), "+c"(b), "+d"(c)
                    : "b"(a), "r"(os->gate) : "cc", "memory");
#endif
  return nr;
}
static inline int xos_write(const struct xos_api *os, int fd, const void *p, unsigned n) {
  return xos_call(os, XOS_WRITE, fd, (uintptr_t)p, n);
}
static inline int xos_read(const struct xos_api *os, int fd, void *p, unsigned n) {
  return xos_call(os, XOS_READ, fd, (uintptr_t)p, n);
}
static inline int xos_open(const struct xos_api *os, const char *path, unsigned flags) {
  return xos_call(os, XOS_OPEN, (uintptr_t)path, flags, 0);
}
static inline int xos_unlink(const struct xos_api *os, const char *path) {
  return xos_call(os, XOS_UNLINK, (uintptr_t)path, 0, 0);
}
static inline int xos_mkdir(const struct xos_api *os, const char *path, unsigned mode) {
  return xos_call(os, XOS_MKDIR, (uintptr_t)path, mode, 0);
}
static inline int xos_rmdir(const struct xos_api *os, const char *path) {
  return xos_call(os, XOS_RMDIR, (uintptr_t)path, 0, 0);
}
static inline int xos_close(const struct xos_api *os, int fd) {
  return xos_call(os, XOS_CLOSE, fd, 0, 0);
}
static inline int xos_lseek(const struct xos_api *os, int fd, int offset, int whence) {
  return xos_call(os, XOS_LSEEK, fd, offset, whence);
}
static inline int xos_ioctl(const struct xos_api *os, int fd, unsigned req, void *p) {
  return xos_call(os, XOS_IOCTL, fd, req, (uintptr_t)p);
}
static inline int xos_stat(const struct xos_api *os, const char *path, struct xos_stat *st) {
  return xos_call(os, XOS_STAT, (uintptr_t)path, (uintptr_t)st, 0);
}
static inline int xos_getdents(const struct xos_api *os, int fd, struct xos_dirent *ent) {
  return xos_call(os, XOS_GETDENTS, fd, (uintptr_t)ent, sizeof *ent);
}
static inline uintptr_t xos_brk(const struct xos_api *os, uintptr_t top) {
  return (uintptr_t)xos_call(os, XOS_BRK, top, 0, 0);
}
static inline _Noreturn void xos_exit(const struct xos_api *os, int status) {
  xos_call(os, XOS_EXIT, status, 0, 0);
  __builtin_unreachable();
}
#endif
