// SPDX-License-Identifier: GPL-3.0-only
// Minimal Linux i386 startup and output for one freestanding tool per ELF.
#ifndef XOS_TOOL_H
#define XOS_TOOL_H

typedef unsigned u32;
#define PTR(p) ((u32)(p))

// The incoming stack contains argc and argv. Align before the cdecl call.
__asm__(".global _start\n"
        "_start:\n"
        "  movl %esp, %edx\n"
        "  subl $8, %esp\n"
        "  leal 4(%edx), %eax\n"
        "  pushl %eax\n"
        "  pushl (%edx)\n"
        "  call tool_main\n"
        "  movl %eax, %ebx\n"
        "  movl $1, %eax\n"
        "  int $0x80\n");

static inline int call(int nr, u32 a, u32 b, u32 c) {
  __asm__ volatile("int $0x80" : "+a"(nr) : "b"(a), "c"(b), "d"(c) : "cc", "memory");
  return nr;
}

static inline int option(const char *arg, char key) {
  return arg[0] == '-' && arg[1] == key && !arg[2];
}

static void emit(int fd, const char *s) {
  unsigned n = 0;
  while (s[n]) ++n;
  while (n) {
    int rc = call(4, fd, PTR(s), n);
    if (rc == -4) continue; // EINTR
    if (rc <= 0) {
      call(1, 1, 0, 0);
      __builtin_unreachable();
    }
    s += rc;
    n -= rc;
  }
}

static inline void out(const char *s) { emit(1, s); }
static inline int error(const char *s, int code) { emit(2, s); return code; }

static inline void number(u32 value) {
  char buf[11];
  unsigned i = 10;
  buf[i] = 0;
  do {
    buf[--i] = '0' + value % 10;
    value /= 10;
  } while (value);
  out(buf + i);
}

#endif
