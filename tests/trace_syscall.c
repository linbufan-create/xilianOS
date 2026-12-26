// SPDX-License-Identifier: GPL-3.0-only
// Test-only observer at the actual asm-to-C boundary. Keep dispatcher results.
#define syscall_dispatch dispatch_impl
#include "../kernel/syscall.c"
#undef syscall_dispatch

int syscall_dispatch(unsigned nr, uint32_t a, uint32_t b, uint32_t c,
                     uint32_t d, uint32_t e, uint32_t f) {
  if (linux_mode && nr == 0x7fffffffu) {
    if (a == 11 && b == 22 && c == 33 && d == 44 && e == 55 && f == 66)
      tn20_puts("ABI six arguments OK\r\n");
    else
      tn20_puts("ABI register mismatch\r\n");
  }
  return dispatch_impl(nr, a, b, c, d, e, f);
}
