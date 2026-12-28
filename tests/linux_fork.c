// SPDX-License-Identifier: GPL-3.0-only
// Run one foreground family on Linux i386 or XilianOS. Use a private cwd.
#include "tools/tool.h"

#define CHECK(x) do { if (!(x)) return __LINE__; } while (0)
#define ID(nr) call(nr, 0, 0, 0)
#define HIGH 0x77f000u
#define SAVE 0x400000u
#define PAGE 4096u
#define DATA ".fork-data"
static volatile u32 marker;
static volatile u32 tls_word = 0x11223344;

static int wait4(int pid, int *status, unsigned options, u32 usage) {
  int nr = 114;
  __asm__ volatile("int $0x80" : "+a"(nr) : "b"(pid), "c"(status), "d"(options), "S"(usage)
                   : "cc", "memory");
  return nr;
}

static int spawn(void) {
  // Leave sentinels in all six registers and the arithmetic flags. A child
  // may have overwritten every one of these at the point where it exits.
  u32 a = 2, b = 11, c = 22, d = 33, s = 44, i = 55;
  __asm__ volatile("pushl %%ebp\n movl $66, %%ebp\n cmpl %%eax, %%eax\n int $0x80\n"
                   "jne 1f\n cmpl $66, %%ebp\n je 2f\n 1: movl $-100, %%eax\n 2: popl %%ebp"
                   : "+a"(a), "+b"(b), "+c"(c), "+d"(d), "+S"(s), "+D"(i)
                   : : "cc", "memory");
  return b == 11 && c == 22 && d == 33 && s == 44 && i == 55 ? (int)a : -100;
}

static u32 map(u32 hint) {
  u32 nr = 192;
  __asm__ volatile("pushl %%ebp\n xorl %%ebp, %%ebp\n int $0x80\n popl %%ebp"
                   : "+a"(nr) : "b"(hint), "c"(PAGE), "d"(3), "S"(0x22), "D"(-1)
                   : "cc", "memory");
  return nr;
}

static u32 tls_read(void) {
  u32 word;
  __asm__ volatile("movl %%gs:0,%0" : "=a"(word) :: "memory");
  return word;
}

int tool_main(int argc, char **argv) {
  int host = argc == 2 && option(argv[1], 'h');
  CHECK(host || argc == 1);
  int parent = ID(20), status = -1;
  int rc = call(7, -1, PTR(&status), 0);
  if (rc == -38) {
    out("i386 fork ENOSYS\n");
    return 77;
  }
  CHECK(rc == -10 && status == -1 && (host || parent == 1));
  if (!host) {
    CHECK(!call(12, PTR("/ram"), 0, 0));
    CHECK(map(SAVE) == SAVE);
    *(volatile u32 *)SAVE = 0x55555555;
    CHECK(spawn() == -12 && *(volatile u32 *)SAVE == 0x55555555);
    CHECK(!call(91, SAVE, PAGE, 0));
  }
  u32 saved = ID(45);
  CHECK((u32)call(45, saved + PAGE, 0, 0) == saved + PAGE);
  CHECK(map(HIGH) == HIGH);
  volatile u32 *mapped = (volatile u32 *)HIGH, *heap = (volatile u32 *)saved;
  *mapped = 0x55667788;
  *heap = 0xdeadbeef;
  marker = 7;
  volatile u32 local = 13;
  u32 desc[4];
  desc[0] = (u32)-1;
  desc[1] = PTR(&tls_word);
  desc[2] = 0xfffff;
  desc[3] = 0x51;
  int tls = host ? -38 : call(243, PTR(desc), 0, 0);
  CHECK(tls == -38 || (!tls && desc[0] == 6));
  if (!tls) {
    __asm__ volatile("movw %0,%%gs" :: "r"((unsigned short)0x33) : "memory");
    CHECK(tls_read() == 0x11223344);
  }
  call(60, 0077, 0, 0);
  CHECK(call(5, PTR(DATA), 0xc2, 0600) == 3);
  CHECK(call(4, 3, PTR("abcd"), 4) == 4 && !call(19, 3, 0, 0));
  char ch;
  if (!host) {
    CHECK(!call(39, PTR(".fork-work"), 0700, 0));
    CHECK(!call(12, PTR(".fork-work"), 0, 0));
  }
  int pid = spawn();
  if (!pid) {
    int me = ID(20);
    CHECK(me != parent && me == ID(224) && ID(64) == parent);
    CHECK(*mapped == 0x55667788 && *heap == 0xdeadbeef && marker == 7 && local == 13);
    if (!host) {
      CHECK(me == 2 && ID(258) == me && call(132, me, 0, 0) == 1);
      CHECK(spawn() == -11 && call(7, -1, PTR(&status), 0) == -10);
      CHECK(call(91, SAVE-PAGE, 2*PAGE, 0) == -22);
      CHECK((u32)call(45, SAVE+1, 0, 0) == saved + PAGE);
      CHECK(call(4, 1, SAVE, 1) == -14);
      CHECK(map(SAVE) == HIGH-PAGE);
    }
    marker = 9;
    local = 17;
    *heap = 0;
    *mapped = 0x11111111;
    if (!tls) {
      CHECK(tls_read() == 0x11223344);
      desc[1] = HIGH;
      CHECK(!call(243, PTR(desc), 0, 0) && tls_read() == 0x11111111);
    }
    CHECK(!call(91, HIGH, PAGE, 0));
    CHECK((u32)call(45, saved, 0, 0) == saved);
    CHECK(call(60, 0002, 0, 0) == 0077);
    CHECK(call(3, 3, PTR(&ch), 1) == 1 && ch == 'a');
    CHECK(!call(55, 3, 2, 1) && !call(6, 3, 0, 0));
    if (!host) {
      CHECK(!call(12, PTR(".."), 0, 0));
      CHECK(call(40, PTR(".fork-work"), 0, 0) == -16);
      CHECK(call(301, -100, PTR(".fork-work/"), 0x200) == -16);
    }
    CHECK(call(5, PTR(DATA), 0, 0) == 3);
    if (host) CHECK(!call(12, PTR(".."), 0, 0));
    CHECK(call(11, PTR("/ram/.no-child"), PTR(argv), 0) == -2);
    call(252, 0x123, 0, 0);
    return 99;
  }
  CHECK(pid > 0 && ID(20) == parent);
  if (!host) {
    CHECK(spawn() == -11 && call(7, pid+1, PTR(&status), 0) == -10);
    CHECK(call(7, pid, 1, 0) == -14 && call(7, pid, 0, 4) == -22);
    CHECK(wait4(pid, &status, 0, PTR(&status)) == -95 && status == -1);
  }
  CHECK(wait4(pid, &status, host ? 0 : 1, 0) == pid && status == 0x2300);
  CHECK(call(7, -1, 0, 0) == -10);
  CHECK(marker == 7 && local == 13 && *heap == 0xdeadbeef && *mapped == 0x55667788);
  CHECK((u32)ID(45) == saved + PAGE);
  if (!tls) CHECK(tls_read() == 0x11223344);
  CHECK(!call(55, 3, 1, 0) && call(3, 3, PTR(&ch), 1) == 1 && ch == 'b');
  CHECK(!call(6, 3, 0, 0) && call(60, 0022, 0, 0) == 0077);
  if (!host) {
    CHECK(!call(12, PTR(".."), 0, 0));
    CHECK(!call(40, PTR(".fork-work"), 0, 0));
  }
  CHECK(!call(10, PTR(DATA), 0, 0));
  if (!host) {
    CHECK(map(SAVE) == SAVE && !*(volatile u32 *)SAVE);
    CHECK(!call(91, SAVE, PAGE, 0));
  }
  int next = spawn();
  if (!next) return 42;
  CHECK(next > 0 && next != pid && call(7, 0, PTR(&status), 0) == next && status == 0x2a00);
  CHECK(wait4(-1, 0, 0, 0) == -10);
  out("i386 fork wait OK\n");
  return 0;
}
