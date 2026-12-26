// SPDX-License-Identifier: GPL-3.0-only
// Invoked by run :idt with kernel-installed probe vectors.
#include "syscall.h"

int xos_main(int argc, const char *const argv[], const struct xos_api *os) {
  (void)argc;
  (void)argv;
  struct __attribute__((packed)) { uint16_t limit; uint32_t base; } desc;
  __asm__ volatile ("sidtl %0" : "=m"(desc));
  if (!desc.base || desc.limit != 2047) return 1;
  unsigned result;
  __asm__ volatile ("int $0x81" : "=a"(result) : : "cc", "memory");
  if (result != 0x81) return 2;
  __asm__ volatile ("int3" : "=a"(result) : : "cc", "memory");
  if (result != 0x84) return 3;
  __asm__ volatile ("xorl %%eax, %%eax\ninto" : "=a"(result) : : "cc", "memory");
  if (result) return 4;
  __asm__ volatile ("addl $1, %%eax\ninto" : "=a"(result) : "0"(0x7fffffff) : "cc", "memory");
  if (result != 4) return 5;
  __asm__ volatile ("int $0xff" : "=a"(result) : : "cc", "memory");
  if (result != 0xff) return 6;
  static const char ok[] = "IDT OK: INT3 INTO 80 81 FF\n";
  if (xos_write(os, 1, ok, sizeof ok - 1) != (int)sizeof ok - 1) return 7;
  xos_exit(os, 0);
}
