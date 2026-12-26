// SPDX-License-Identifier: GPL-3.0-only
// Run without arguments for a self-check, with "-" for stdin, or with a file path.
#include "syscall.h"

int xos_main(int argc, const char *const argv[], const struct xos_api *os) {
#ifdef XOS_INT80
  // The error result must not clobber argument registers, arithmetic flags or ESP.
  int rc = 999;
  unsigned a = 11, b = 22, c = 33;
  __asm__ volatile ("movl %%esp, %%esi\n"
                    "stc\n"
                    "int $0x80\n"
                    "jnc 1f\n"
                    "cmpl %%esp, %%esi\n"
                    "je 2f\n"
                    "1: xorl %%eax, %%eax\n"
                    "2:" : "+a"(rc), "+b"(a), "+c"(b), "+d"(c)
                    : : "esi", "cc", "memory");
  if (rc != -38 || a != 11 || b != 22 || c != 33) return 15;
  if (xos_write(os, 1, "INT 80h OK\n", 11) != 11) return 16;
#endif
  uintptr_t base = xos_brk(os, 0);
  if (base < 0x100000 || base >= 0x780000 || xos_brk(os, base + 1024) != base + 1024)
    return 1;
  char *buf = (char *)base;
  buf[1] = 'x';
  if (xos_brk(os, base) != base || xos_brk(os, base - 1) != base ||
      xos_brk(os, 0x780001) != base || xos_brk(os, base + 1024) != base + 1024 ||
      buf[1] != 0) return 2;
  if (xos_call(os, 999, 0, 0, 0) != -38 || xos_write(os, 1, (void *)1, 1) != -14 ||
      xos_read(os, 3, buf, 1) != -9 || xos_open(os, "X", 1) != -30 ||
      xos_close(os, 9) != -9 || xos_write(os, 0, buf, 1) != -9) return 3;
  if (xos_write(os, 1, buf + 1023, 2) != -14 ||
      xos_read(os, 0, buf, 0) || xos_write(os, 1, buf, 0) ||
      xos_open(os, (const char *)1, 0) != -14) return 11;
  if (xos_stat(os, "/", (struct xos_stat *)(buf + 1023)) != -14 ||
      xos_getdents(os, 3, (struct xos_dirent *)(buf + 1020)) != -14 ||
      xos_call(os, XOS_GETDENTS, 3, base, 1) != -22 ||
      xos_lseek(os, 3, 0, 0) != -9) return 14;
  if (argc == 1) {
    if (xos_write(os, 2, "stderr\n", 7) != 7 ||
        xos_write(os, 1, "brk OK\n", 7) != 7) return 4;
    if (xos_close(os, 2) || xos_close(os, 2) != -9 ||
        xos_write(os, 2, buf, 1) != -9) return 12;
    xos_exit(os, 42);
  }
  if (argv[1][0] == '-' && !argv[1][1]) {
    int n = xos_read(os, 0, buf, 1);
    if (!n) xos_exit(os, 0);
    if (n < 0) return 5;
    if (buf[0] != '\n') {
      int rest = xos_read(os, 0, buf + 1, 63);
      if (rest <= 0) return 13;
      n += rest;
    }
    if (xos_write(os, 1, buf, n) != n) return 5;
    xos_exit(os, 0);
  }
  int fd = xos_open(os, argv[1], 0);
  if (fd < 0) return fd;
  int second = xos_open(os, argv[1], 0);
  if (fd != 3 || second != 4) return 6;
  int n = xos_read(os, fd, buf, 1);
  if (n < 0) return n;
  if (xos_read(os, second, buf + 1, 1) != n || (n && buf[0] != buf[1])) return 7;
  if (xos_close(os, second) || xos_close(os, second) != -9 ||
      xos_read(os, second, buf, 1) != -9) return 8;
  if (xos_open(os, argv[1], 0) != 4 || xos_open(os, argv[1], 0) != 5 ||
      xos_open(os, argv[1], 0) != 6 || xos_open(os, argv[1], 0) != -24) return 9;
  if (argc > 2) {
    int rest = xos_read(os, fd, buf + 1, 1023);
    if (rest != 523 || buf[510] != 'A' || buf[511] != 13 || buf[512] != 10 ||
        xos_read(os, fd, buf, 1) != 0) return 10;
  }
  // Intentionally leave the rest open to exercise cleanup.
  xos_write(os, 1, "file OK\n", 8);
  xos_exit(os, 0);
}
