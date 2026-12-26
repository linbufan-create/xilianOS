// SPDX-License-Identifier: GPL-3.0-only
// One freestanding Linux i386 image for both WSL and the compact CPU.
typedef unsigned u32;
struct vec { void *buf; u32 len; };
#define PTR(x) ((u32)(x))
#define CHECK(x) do { if (!(x)) return __LINE__; } while (0)
#define ID(nr) call(nr, 0, 0, 0)
#define PAGE 4096u
static inline int call(int nr, u32 a, u32 b, u32 c) {
  __asm__ volatile("int $0x80" : "+a"(nr) : "b"(a), "c"(b), "d"(c) : "cc", "memory");
  return nr;
}

static int limits(u32 resource, u32 *out) {
  int nr = 340;
  __asm__ volatile("int $0x80" : "+a"(nr) : "b"(0), "c"(resource), "d"(0), "S"(out)
                   : "cc", "memory");
  return nr;
}

static u32 map(u32 addr, u32 len) {
  u32 nr = 192;
  __asm__ volatile("pushl %%ebp\n xorl %%ebp, %%ebp\n int $0x80\n popl %%ebp"
                   : "+a"(nr) : "b"(addr), "c"(len), "d"(3), "S"(0x22), "D"(-1)
                   : "cc", "memory");
  return nr;
}

int check_memory(int argc, char **argv) {
  CHECK(argc == 2 || argc == 3);
  int board = argv[1][0] == '/' && argv[1][1] == 'r' &&
              argv[1][2] == 'a' && argv[1][3] == 'm' && !argv[1][4];
  CHECK(ID(20) > 0 && ID(224) == ID(20) && ID(64) >= 0);
  CHECK(ID(65) == ID(132) && ID(147) > 0);
  CHECK(ID(24) == ID(199) && ID(47) == ID(200));
  CHECK(ID(49) == ID(201) && ID(50) == ID(202));
  u32 lim[5];
  lim[2] = lim[4] = 0xfeed;
  CHECK(!call(76, 7, PTR(lim), 0) && lim[0] && lim[2] == 0xfeed);
  u32 files = lim[0];
  CHECK(!call(191, 7, PTR(lim), 0) && lim[0] == files && lim[2] == 0xfeed);
  CHECK(!limits(7, lim) && lim[0] == files && lim[4] == 0xfeed);
  CHECK(call(191, 7, 0, 0) == -14 && limits(0xffffffffu, lim) == -22);
  if (board) {
    CHECK(files == 32 && !lim[1] && lim[2] == 32 && !lim[3]);
    CHECK(!limits(3, lim) && lim[0] == 0x70000 && lim[2] == lim[0]);
    CHECK(!limits(9, lim) && lim[0] == 0x6f0000 && lim[2] == lim[0]);
    CHECK(call(340, 0, 7, PTR(lim)) == -95);
  }
  CHECK(call(122, 0, 0, 0) == -14);
  CHECK(map(0, 0) == (u32)-22);
  u32 old = ID(45);
  CHECK((u32)call(45, old + 16, 0, 0) == old + 16);
  u32 base = map(0, 2 * PAGE + 1);
  CHECK(base && base < (u32)-4095 && !(base & (PAGE-1)));
  volatile char *p = (char *)base;
  CHECK(!p[0] && !p[PAGE] && !p[2 * PAGE] && !p[3 * PAGE - 1]);
  p[0] = 'a';
  p[PAGE] = 'b';
  p[2 * PAGE] = 'c';
  CHECK(call(91, base + 1, PAGE, 0) == -22);
  CHECK(!call(91, base + PAGE, 1, 0));
  CHECK(call(122, base + PAGE, 0, 0) == -14);
  CHECK(map(base + PAGE, PAGE) == base + PAGE);
  CHECK(!p[PAGE] && p[0] == 'a' && p[2 * PAGE] == 'c');
  p[PAGE + 390] = '!';
  CHECK(!call(122, base + PAGE, 0, 0));
  CHECK(p[PAGE] && p[PAGE + 260] && p[PAGE + 390] == '!');
  if (board) {
    CHECK(p[PAGE] == 'X' && p[PAGE + 1] == 'i');
    CHECK(map(0, 0xffffffffu) == (u32)-12);
    CHECK(call(91, base, 0xffffffffu, 0) == -22);
    // Every launch must reclaim the page left live at exit below.
    CHECK(base == 0x780000u - 3 * PAGE);
    CHECK(call(132, 2, 0, 0) == -3 && call(147, 2, 0, 0) == -3);
    CHECK(ID(20) == 1 && ID(64) == 0 && ID(199) == 1000 && ID(202) == 1000);
    CHECK(p[PAGE + 260] == 'i' && p[PAGE + 261] == '3');
    CHECK((u32)call(45, base + 1, 0, 0) == old + 16);
    CHECK(call(122, base - 1, 0, 0) == -14);
  }
  CHECK((u32)call(45, old, 0, 0) == old);

  char name[144];
  unsigned i = 0;
  while (i < 128 && argv[1][i]) { name[i] = argv[1][i]; ++i; }
  CHECK(i && i < 128);
  for (unsigned j = 0; j < sizeof "/stage3"; ++j) name[i++] = "/stage3"[j];
  int fd = call(5, PTR(name), 0xc2, 0600);
  CHECK(fd == 3);
  CHECK(!call(10, PTR(name), 0, 0));
  struct vec *v = (struct vec *)(base + PAGE);
  v[0] = (struct vec){(void *)base, 1};
  v[1] = (struct vec){0, 0};
  v[2] = (struct vec){"bcd", 3};
  CHECK(call(146, -1, PTR(v), 3) == -9);
  if (board) CHECK(call(145, 1, PTR(v), 3) == -9 && call(146, 0, PTR(v), 3) == -9);
  CHECK(call(146, fd, 0, 0) == 0);
  CHECK(call(146, fd, 0, 1) == -14);
  CHECK(call(146, fd, PTR(v), 1025) == -22);
  if (board) {
    v[2].len = 0x7fffffffu;
    CHECK(call(146, fd, PTR(v), 3) == -22 && call(19, fd, 0, 1) == 0);
    v[2].len = 3;
  }
  CHECK(call(146, fd, PTR(v), 3) == 4);
  int alias = call(41, fd, 0, 0);
  CHECK(alias == 4 && call(19, alias, 0, 0) == 0);
  // The first destination overwrites part of the next descriptor.
  v[0] = (struct vec){&v[1], 2};
  v[1] = (struct vec){(void *)(base + 2 * PAGE), 3};
  CHECK(call(145, alias, PTR(v), 2) == 4);
  CHECK(((char *)&v[1])[0] == 'a' && ((char *)&v[1])[1] == 'b');
  CHECK(p[2 * PAGE] == 'c' && p[2 * PAGE + 1] == 'd');
  CHECK(call(19, fd, 0, 1) == 4 && call(145, fd, PTR(v), 1) == 0);
  if (board) {
    v[1] = (struct vec){0, 2};
    CHECK(call(146, alias, PTR(v), 2) == 2 && call(19, fd, 0, 1) == 6);
    CHECK(call(145, fd, 0xffffffffu, 1) == -14);
  }
  CHECK(!call(6, fd, 0, 0) && !call(6, alias, 0, 0));
  if (argc == 3) {
    CHECK(board && argv[2][0] == 'i');
    // A line ending exactly at a vector boundary must not request another.
    v[0] = (struct vec){(void *)base, 2};
    v[1] = (struct vec){(void *)(base + 2 * PAGE), 2};
    v[2] = (struct vec){(void *)(base + 4), 1};
    CHECK(call(145, 0, PTR(v), 3) == 4);
    CHECK(p[0] == 'a' && p[1] == 'b' && p[2 * PAGE] == 'c' && p[2 * PAGE + 1] == '\n');
  }
  CHECK(!call(91, base, 3 * PAGE, 0));
  CHECK(call(146, 1, PTR(v), 1) == -14);
  // Exercise a larger allocation, including both sides of a 64 KiB boundary.
  unsigned large = map(0, 16 * PAGE + 1);
  CHECK(large && large < (u32)-4095);
  volatile char *buf = (char *)large;
  CHECK(!buf[16 * PAGE - 1] && !buf[16 * PAGE]);
  buf[16 * PAGE - 1] = 'Y';
  buf[16 * PAGE] = 'Z';
  CHECK(buf[16 * PAGE - 1] == 'Y' && buf[16 * PAGE] == 'Z');
  CHECK(!call(91, large, 16 * PAGE + 1, 0));
  if (board) {
    u32 last = map(0, 1);
    CHECK(last == 0x780000u - PAGE);
    *(volatile char *)last = 'x';
  }
  struct vec out[2];
  out[0] = (struct vec){"i386 ", 5};
  out[1] = (struct vec){"memory OK\n", 10};
  CHECK(call(146, 1, PTR(out), 2) == 15);
  return 0;
}

__asm__(".global _start\n"
        "_start:\n"
        "  movl %esp, %edx\n"
        "  subl $8, %esp\n"
        "  leal 4(%edx), %eax\n"
        "  pushl %eax\n"
        "  pushl (%edx)\n"
        "  call check_memory\n"
        "  movl %eax, %ebx\n"
        "  movl $1, %eax\n"
        "  int $0x80\n");
