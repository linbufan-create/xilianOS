// SPDX-License-Identifier: GPL-3.0-only
// Native i386 (-h) and XilianOS use the same ELF. Never replace a live mapping.
#include "tools/tool.h"

#define PAGE 4096u
#define BASE 0x300000u
#define BLOCK (BASE + 2 * PAGE)
#define NOREPLACE 0x100000u
#define ANON (NOREPLACE | 0x22u)
#define FILE_MAP (NOREPLACE | 2u)
#define MAYMOVE 1u
#define NAME ".remap"
#define CHECK(x) do { if (!(x)) return fail(__LINE__); } while (0)
#define GOOD(a) ((a) && (a) < (u32)-4095 && !((a) & (PAGE - 1)))
#define UNMAP(a,n) call(91,a,n,0)
#define FRESH(a,n) map(a,n,3,ANON,-1)

static int fail(int line) {
  out("remap check ");
  number(line);
  out("\n");
  return 1;
}

static u32 map(u32 hint, u32 len, u32 prot, u32 flags, int fd) {
  u32 nr = 192;
  __asm__ volatile("pushl %%ebp\n xorl %%ebp, %%ebp\n int $0x80\n popl %%ebp"
                   : "+a"(nr) : "b"(hint), "c"(len), "d"(prot), "S"(flags), "D"(fd)
                   : "cc", "memory");
  return nr;
}

static u32 resize(u32 a, u32 old, u32 len, u32 flags) {
  u32 nr = 163;
  __asm__ volatile("int $0x80" : "+a"(nr)
                   : "b"(a), "c"(old), "d"(len), "S"(flags), "D"(0x360000)
                   : "cc", "memory");
  return nr;
}

static int blank(u32 page) {
  volatile u32 *p = (volatile u32 *)page;
  for (unsigned i = 0; i < PAGE / sizeof *p; ++i)
    if (p[i]) return 0;
  return 1;
}

int tool_main(int argc, char **argv) {
  int host = argc == 2 && option(argv[1], 'h');
  CHECK(host || argc == 1);
  u32 first = FRESH(BASE, 1);
  if (!host && first == (u32)-95) {
    CHECK(resize(BASE, PAGE, PAGE, 0) == (u32)-38);
    out("i386 remap unavailable\n");
    return 77;
  }
  CHECK(first == BASE && blank(BASE));
  volatile char *p = (volatile char *)BASE;
  p[0] = 'A';
  p[PAGE-1] = 'B';
  CHECK(FRESH(BASE, 1) == (u32)-17);
  CHECK(FRESH(BASE-PAGE, PAGE+1) == (u32)-17);
  CHECK(FRESH(BASE-PAGE, PAGE) == BASE-PAGE && !UNMAP(BASE-PAGE, PAGE));
  CHECK(FRESH(BASE+1, 1) == (u32)-22);
  CHECK(resize(BASE+1, PAGE, PAGE, 0) == (u32)-22);
  CHECK(resize(BASE, PAGE, 0, 0) == (u32)-22);
  CHECK(resize(BASE, PAGE, 2*PAGE, 2) == (u32)-22);
  if (!host) {
    CHECK(FRESH(0x100000, 0x680000) == (u32)-17);
    CHECK(FRESH(0x780000, 1) == (u32)-12);
    CHECK(FRESH(0x77f000, PAGE+1) == (u32)-12);
    CHECK(resize(BASE, 0, PAGE, MAYMOVE) == (u32)-22);
    CHECK(resize(BASE, PAGE, 2*PAGE, 3) == (u32)-95);
    CHECK(resize(BASE, PAGE, 0xffffffffu, MAYMOVE) == (u32)-12);
    CHECK(resize(BASE, PAGE+1, 3*PAGE, MAYMOVE) == (u32)-14);
  }

  // Page rounding applies to the old span as well as the new one.
  CHECK(resize(BASE, 1, PAGE+1, 0) == BASE && blank(BASE+PAGE));
  CHECK(p[0] == 'A' && p[PAGE-1] == 'B');
  p[2*PAGE-1] = 'C';
  CHECK(resize(BASE, 2*PAGE, PAGE+1, 0) == BASE && p[2*PAGE-1] == 'C');
  CHECK(resize(BASE, PAGE+1, 1, 0) == BASE);
  if (!host) CHECK(call(4, 1, BASE+PAGE, 1) == -14);
  CHECK(resize(BASE, PAGE, 2*PAGE, 0) == BASE && blank(BASE+PAGE));
  p[PAGE] = 'D';
  p[2*PAGE-1] = 'E';

  // A read-only file mapping blocks in-place growth without merging with
  // the anonymous VMA on Linux. Unlink only the file we created exclusively.
  int fd = call(5, PTR(NAME), 0xc2, 0600);
  CHECK(fd >= 3 && !call(10, PTR(NAME), 0, 0));
  CHECK(call(4, fd, PTR("file"), 4) == 4);
  u32 args[6] = {BLOCK, 1, 1, FILE_MAP, fd, 0};
  CHECK(map(BLOCK, 1, 1, FILE_MAP, fd) == BLOCK);
  CHECK(call(90, PTR(args), 0, 0) == -17);
  CHECK(!UNMAP(BLOCK, 1) && (u32)call(90, PTR(args), 0, 0) == BLOCK);
  CHECK(map(BLOCK, 1, 1, FILE_MAP, fd) == (u32)-17);
  CHECK(!call(6, fd, 0, 0));
  volatile char *file = (volatile char *)BLOCK;
  CHECK(file[0] == 'f' && file[3] == 'e' && !file[4]);
  if (!host) CHECK(resize(BLOCK, PAGE, 2*PAGE, MAYMOVE) == (u32)-95);
  CHECK(resize(BASE, PAGE+1, 2*PAGE+1, 0) == (u32)-12);
  CHECK(p[0] == 'A' && p[PAGE-1] == 'B' && p[PAGE] == 'D' && p[2*PAGE-1] == 'E');
  CHECK(file[0] == 'f' && FRESH(BLOCK, PAGE) == (u32)-17);

  u32 moved = resize(BASE, PAGE+1, 2*PAGE+1, MAYMOVE);
  CHECK(GOOD(moved) && moved != BASE && blank(moved+2*PAGE));
  volatile char *q = (volatile char *)moved;
  CHECK(q[0] == 'A' && q[PAGE-1] == 'B' && q[PAGE] == 'D' && q[2*PAGE-1] == 'E');
  CHECK(file[0] == 'f' && file[3] == 'e' && !UNMAP(BLOCK, 1));
  CHECK(FRESH(BASE, PAGE) == BASE && blank(BASE));
  CHECK(FRESH(BASE+PAGE, PAGE) == BASE+PAGE && blank(BASE+PAGE));
  if (!host) {
    // Two independent allocations can be adjacent without forming one span.
    p[0] = '1';
    p[PAGE] = '2';
    CHECK(resize(BASE, 2*PAGE, 3*PAGE, MAYMOVE) == (u32)-14);
    CHECK(p[0] == '1' && p[PAGE] == '2');
  }
  CHECK(!UNMAP(BASE, 2*PAGE));
  int pid = call(2, 0, 0, 0);
  CHECK(pid >= 0);
  if (!pid) {
    if (!host) {
      CHECK(FRESH(0x400000, PAGE) == (u32)-17);
      CHECK(FRESH(0x5ff000, PAGE) == (u32)-17);
    }
    CHECK(q[0] == 'A' && q[2*PAGE-1] == 'E');
    CHECK(resize(moved, 2*PAGE+1, PAGE, 0) == moved);
    q[0] = 'Z';
    return 64;
  }
  int status = 0;
  CHECK(call(7, pid, PTR(&status), 0) == pid && status == (64 << 8));
  CHECK(q[0] == 'A' && q[2*PAGE-1] == 'E' && blank(moved+2*PAGE));
  CHECK(!UNMAP(moved, 2*PAGE+1));
  if (!host) CHECK(FRESH(0x400000, 1) == 0x400000 && !UNMAP(0x400000, 1));
  out("i386 remap OK\n");
  return 0;
}
