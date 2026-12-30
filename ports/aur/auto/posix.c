// SPDX-License-Identifier: GPL-3.0-only
// i386 Linux descriptors and mappings for the static automatic AUR profile.
#include <errno.h>
#include <stdarg.h>
#include <stdint.h>
#include <sys/mman.h>
#include "syscall.h"

enum { SYS_DUP = 41, SYS_DUP2 = 63, SYS_MUNMAP = 91, SYS_MREMAP = 163,
       SYS_PREAD64 = 180, SYS_PWRITE64 = 181, SYS_MMAP2 = 192, SYS_DUP3 = 330,
       PAGE = 4096 };

// An address above 2 GiB can be valid on a Linux reference host.
static int result(int rc) {
  if ((unsigned)rc < (unsigned)-4095) return rc;
  errno = -rc;
  return -1;
}

int dup(int fd) { return result(xos_call(NULL, SYS_DUP, fd, 0, 0)); }
int dup2(int fd, int to) { return result(xos_call(NULL, SYS_DUP2, fd, to, 0)); }
int dup3(int fd, int to, int flags) { return result(xos_call(NULL, SYS_DUP3, fd, to, flags)); }

static ssize_t positioned(int nr, int fd, const void *buf, size_t n, off_t offset) {
  // The kernel expects the signed offset in EDI:ESI even with 32-bit off_t.
  __asm__ volatile("int $0x80" : "+a"(nr)
                   : "b"(fd), "c"(buf), "d"(n), "S"(offset), "D"(-(offset < 0))
                   : "cc", "memory");
  return result(nr);
}

ssize_t pread(int fd, void *buf, size_t n, off_t offset) {
  return positioned(SYS_PREAD64, fd, buf, n, offset);
}
ssize_t pwrite(int fd, const void *buf, size_t n, off_t offset) {
  return positioned(SYS_PWRITE64, fd, buf, n, offset);
}

int getpagesize(void) { return PAGE; }

void *mmap(void *hint, size_t length, int prot, int flags, int fd, off_t offset) {
  if (offset < 0 || offset % PAGE) {
    errno = EINVAL;
    return MAP_FAILED;
  }
  // mmap2 receives the page offset in EBP. Save it before moving the stack
  // pointer, since the compiler may address this operand relative to ESP.
  unsigned pages = (unsigned)offset / PAGE;
  int nr = SYS_MMAP2;
  __asm__ volatile("pushl %[off]\n pushl %%ebp\n movl 4(%%esp), %%ebp\n"
                   "int $0x80\n popl %%ebp\n addl $4, %%esp"
                   : "+a"(nr) : "b"(hint), "c"(length), "d"(prot), "S"(flags),
                     "D"(fd), [off] "m"(pages) : "cc", "memory");
  return (void *)result(nr);
}

int munmap(void *addr, size_t len) {
  return result(xos_call(NULL, SYS_MUNMAP, (uintptr_t)addr, len, 0));
}

void *mremap(void *addr, size_t old_len, size_t new_len, int flags, ...) {
  void *fixed = NULL;
  if (flags & MREMAP_FIXED) {
    va_list ap;
    va_start(ap, flags);
    fixed = va_arg(ap, void *);
    va_end(ap);
  }
  int nr = SYS_MREMAP;
  __asm__ volatile("int $0x80" : "+a"(nr)
                   : "b"(addr), "c"(old_len), "d"(new_len), "S"(flags), "D"(fixed)
                   : "cc", "memory");
  return (void *)result(nr);
}
