// SPDX-License-Identifier: GPL-3.0-only
// One static ELF for i386 Linux (-h), XilianOS and the FAT fixture (-f).
#include "tools/tool.h"

#define PAGE 4096u
#define NAME ".filemap"
#define OPEN(s,f) call(5,PTR(s),f,0600)
#define CLOSE(fd) call(6,fd,0,0)
#define UNMAP(a,n) call(91,a,n,0)
#define CHECK(x) do { if (!(x)) return fail(__LINE__); } while (0)
#define GOOD(a) ((u32)(a) && (u32)(a)<(u32)-4095 && !((u32)(a)&(PAGE-1)))

static int fail(int line) {
  out("filemap check ");
  number(line);
  out("\n");
  return 1;
}

static u32 map(u32 hint, u32 len, u32 prot, u32 flags, int fd, u32 offset) {
  u32 nr = 192;
  __asm__ volatile("pushl %[off]\n pushl %%ebp\n movl 4(%%esp), %%ebp\n"
                   "int $0x80\n popl %%ebp\n addl $4, %%esp"
                   : "+a"(nr) : "b"(hint), "c"(len), "d"(prot), "S"(flags),
                     "D"(fd), [off] "m"(offset) : "cc", "memory");
  return nr;
}

static int fixture(void) {
  const u32 hint = 0x310000;
  int fd = OPEN("/sd/broken.txt", 0);
  CHECK(fd >= 3 && map(hint, 1, 1, 2, fd, 0) == (u32)-5);
  CHECK(call(19, fd, 0, 1) == 0 && !CLOSE(fd));
  // The failed read must release the page. The next request should get
  // the same hint and data from both fragments of MESSAGE.TXT.
  fd = OPEN("/sd/message.txt", 0);
  CHECK(fd >= 3 && call(19, fd, 5, 0) == 5);
  CHECK(map(hint, 1, 3, 2, fd, 0) == hint);
  volatile char *m = (volatile char *)hint;
  CHECK(m[0] == 'A' && m[510] == 'A' && m[511] == 13 && m[512] == 10);
  CHECK(m[518] == 27 && m[523] == 'o' && !m[524] && !m[4095]);
  m[5] = 'Z';
  char c = 0;
  CHECK(call(3, fd, PTR(&c), 1) == 1 && c == 'A' && !CLOSE(fd));
  CHECK(m[5] == 'Z' && !UNMAP(hint, 1));
  out("i386 filemap FAT OK\n");
  return 0;
}

static int installed(const char *name) {
  int fd = OPEN(name, 0);
  CHECK(fd >= 3);
  int n = call(19, fd, 0, 2);
  CHECK(n > 4096 && n <= 128*1024);
  u32 a = map(0, n, 1, 2, fd, 0);
  CHECK(GOOD(a) && call(19, fd, 0, 1) == n && !call(19, fd, 0, 0));
  const unsigned char *view = (const unsigned char *)a;
  CHECK(view[0] == 127 && view[1] == 'E' && view[2] == 'L' && view[3] == 'F');
  CHECK(view[4] == 1 && view[5] == 1 && view[18] == 3 && !view[19]);
  unsigned char buf[256];
  for (int i = 0; i < n; ) {
    int got = call(3, fd, PTR(buf), sizeof buf);
    CHECK(got > 0 && got <= n-i);
    for (int j = 0; j < got; ++j) CHECK(view[i+j] == buf[j]);
    i += got;
  }
  CHECK(!CLOSE(fd) && view[0] == 127 && !UNMAP(a, n));
  out("i386 mapped ELF OK\n");
  return 0;
}

int tool_main(int argc, char **argv) {
  if (argc == 2 && option(argv[1], 'f')) return fixture();
  if (argc == 3 && option(argv[1], 'p')) return installed(argv[2]);
  int host = argc == 2 && option(argv[1], 'h');
  CHECK(host || argc == 1);
  int fd = OPEN(NAME, 0xc2);
  CHECK(fd >= 3);
  static char data[PAGE];
  data[0] = 'A';
  data[PAGE-1] = 'Z';
  CHECK(call(4, fd, PTR(data), PAGE) == PAGE);
  CHECK(call(4, fd, PTR("tail"), 4) == 4 && call(19, fd, 9, 0) == 9);
  int alias = call(41, fd, 0, 0);
  CHECK(alias >= 3);
  u32 a = map(0, PAGE+1, 3, 2, alias, 0);
  if (a == (u32)-95) {
    CHECK(call(90, 0, 0, 0) == -38 && !CLOSE(alias) && !CLOSE(fd));
    CHECK(!call(10, PTR(NAME), 0, 0));
    out("i386 filemap unavailable\n");
    return 77;
  }
  CHECK(GOOD(a));
  u32 b = map(a, 1, 1, 2, fd, 1);
  CHECK(GOOD(b) && b != a && b != a+PAGE);
  volatile char *pa = (volatile char *)a, *pb = (volatile char *)b;
  CHECK(pa[0] == 'A' && pa[PAGE-1] == 'Z' && pa[PAGE] == 't' && pa[PAGE+3] == 'l');
  CHECK(!pa[PAGE+4] && !pa[2*PAGE-1] && pb[0] == 't' && pb[3] == 'l' && !pb[4]);
  CHECK(call(19, fd, 0, 1) == 9 && !CLOSE(alias));
  pa[PAGE] = 'X';
  CHECK(pb[0] == 't');
  u32 args[] = {0, 4, 1, 2, fd, PAGE};
  u32 c = call(90, PTR(args), 0, 0);
  CHECK(GOOD(c) && *(char *)c == 't' && !UNMAP(c, 4));
  args[5]++;
  CHECK(call(90, PTR(args), 0, 0) == -22 && call(90, 1, 0, 0) == -14);
  CHECK(map(0, PAGE, 1, 2, alias, 0) == (u32)-9);
  int wo = OPEN(NAME, 1);
  CHECK(wo >= 3 && map(0, 1, 3, 2, wo, 0) == (u32)-13 && !CLOSE(wo));
  int ro = OPEN(NAME, 0);
  CHECK(ro >= 3);
  c = map(0, 1, 3, 0x1802, ro, 1);
  CHECK(GOOD(c) && !CLOSE(ro));
  *(volatile char *)c = 'Y';
  CHECK(!UNMAP(c, 1) && call(19, fd, 0, 1) == 9);
  int special = OPEN("/dev/null", 0);
  CHECK(special >= 3 && map(0, 1, 1, 2, special, 0) == (u32)-19 && !CLOSE(special));
  special = OPEN("/dev/null", 1);
  CHECK(special >= 3 && map(0, 1, 1, 2, special, 0) == (u32)-13 && !CLOSE(special));
  int pipe[2];
  CHECK(!call(42, PTR(pipe), 0, 0));
  CHECK(map(0, 1, 1, 2, pipe[0], 0) == (u32)-19);
  CHECK(map(0, 1, 1, 2, pipe[1], 0) == (u32)-13);
  CHECK(!CLOSE(pipe[0]) && !CLOSE(pipe[1]));
  if (!host) {
    CHECK(map(0, 1, 3, 2, fd, 0x100000) == (u32)-95);
    CHECK(map(0, PAGE+1, 3, 2, fd, 1) == (u32)-95);
    CHECK(map(0, 0xffffffffu, 3, 2, fd, 0) == (u32)-12);
    CHECK(map(a, PAGE, 3, 0x12, fd, 0) == (u32)-95);
    CHECK(map(0, 1, 1, 1, fd, 0) == (u32)-95);
    CHECK(map(0, 1, 0, 2, fd, 0) == (u32)-95);
    CHECK(map(0, 0, 3, 2, fd, 0) == (u32)-22);
    CHECK(call(90, 0x7effec, 0, 0) == -14);
    special = OPEN("/ram", 0x10000);
    CHECK(special >= 3 && map(0, 1, 1, 2, special, 0) == (u32)-19 && !CLOSE(special));
  }
  CHECK(call(19, fd, PAGE, 0) == PAGE);
  char ch;
  CHECK(call(3, fd, PTR(&ch), 1) == 1 && ch == 't');
  CHECK(!call(10, PTR(NAME), 0, 0) && !CLOSE(fd));
  CHECK(pa[PAGE] == 'X' && pb[0] == 't' && !UNMAP(b, 1));
  int pid = call(2, 0, 0, 0);
  CHECK(pid >= 0);
  if (!pid) {
    CHECK(pa[0] == 'A' && pa[PAGE] == 'X');
    pa[0] = 'C';
    CHECK(!UNMAP(a+PAGE, 1));
    return 63;
  }
  int status = 0;
  CHECK(call(7, pid, PTR(&status), 0) == pid && status == (63 << 8));
  CHECK(pa[0] == 'A' && pa[PAGE] == 'X' && !UNMAP(a, 1));
  if (!host) {
    CHECK(call(4, 1, a, 1) == -14);
    CHECK(map(a, 1, 3, 0x22, -1, 0) == a && !pa[0] && !UNMAP(a, 1));
  }
  CHECK(pa[PAGE] == 'X' && !UNMAP(a+PAGE, 4));
  out("i386 filemap OK\n");
  return 0;
}
