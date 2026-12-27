// SPDX-License-Identifier: GPL-3.0-only
// Freestanding i386 probe. Inspect raw UAPI offsets independently of apps/fb.h.
typedef unsigned u32;
typedef unsigned char u8;
struct vec { void *buf; u32 len; };
#define PTR(x) ((u32)(x))
#define CHECK(x) do { if (!(x)) return __LINE__; } while (0)

static inline int call(int nr, u32 a, u32 b, u32 c) {
  __asm__ volatile("int $0x80" : "+a"(nr) : "b"(a), "c"(b), "d"(c) : "cc", "memory");
  return nr;
}

int check_display(void) {
  const char *name = "/dev/fb0";
  u32 info[42], st[24];
  int fd = call(5, PTR(name), 2, 0);
  CHECK(fd == 3);
  CHECK(!call(197, fd, PTR(st), 0));
  CHECK((st[4] & 0170000) == 0020000 && st[8] == 0x1d00 && st[11] == 19200);
  CHECK(!call(106, PTR(name), PTR(info), 0));
  CHECK(info[1] == st[22] && info[4] == 0x1d00 && info[5] == 19200);
  info[0] = info[41] = 0x12345678;
  CHECK(!call(54, fd, 0x4600, PTR(info+1)));
  CHECK(info[0] == 0x12345678 && info[41] == 0x12345678);
  CHECK(info[1] == 160 && info[2] == 120 && info[3] == 160 && info[4] == 120);
  CHECK(info[7] == 8 && info[9] == 5 && info[10] == 3 && info[12] == 2 &&
        info[13] == 3 && info[15] == 0 && info[16] == 2 && !info[19] && !info[40]);
  info[17] = 0x87654321;
  CHECK(!call(54, fd, 0x4602, PTR(info)));
  CHECK(info[0] == 0x696c6958 && !info[4] && info[5] == 19200 && !info[6]);
  CHECK(info[8] == 2 && info[11] == 160 && !info[16] && info[17] == 0x87654321);
  CHECK(call(54, fd, 0x4601, PTR(info)) == -25);
  CHECK(call(54, fd, 0x4602, 0) == -14 && call(54, fd, 0x4600, 0xfffffff0) == -14);
  CHECK(call(54, 1, 0x4602, PTR(info)) == -25 && call(54, 99, 0x4602, PTR(info)) == -9);
  int other = call(5, PTR(name), 0, 0);
  int alias = call(41, fd, 0, 0);
  CHECK(other == 4 && alias == 5);
  CHECK(call(4, other, PTR(st), 1) == -9 && call(55, fd, 4, 1024) == -22);
  CHECK(call(19, alias, -3, 2) == 19197);
  u8 a[4] = {0x22, 0x33, 0x44, 0x55}, b[4] = {0};
  struct vec v[2] = {{a, 1}, {a + 1, 3}};
  CHECK(call(146, fd, PTR(v), 2) == 3 && call(19, alias, 0, 1) == 19200);
  CHECK(call(4, alias, PTR(a), 1) == -28 && !call(3, fd, PTR(b), 1));
  CHECK(call(19, alias, 1, 1) == -22 && call(19, other, -1, 0) == -22);
  CHECK(!call(19, other, 0, 1) && call(19, other, -3, 2) == 19197);
  v[0].buf = b; v[1].buf = b + 1;
  CHECK(call(145, other, PTR(v), 2) == 3);
  CHECK(b[0] == 0x22 && b[1] == 0x33 && b[2] == 0x44 && !b[3]);
  CHECK(!call(6, fd, 0, 0) && call(54, fd, 0x4600, PTR(info)) == -9);
  CHECK(!call(54, alias, 0x4600, PTR(info)));
  CHECK(!call(6, alias, 0, 0) && !call(6, other, 0, 0));

  fd = call(5, PTR("/dev/console"), 1, 0);
  CHECK(fd == 3 && call(19, fd, 0, 0) == -29);
  CHECK(call(4, 1, PTR("i386 fb0 OK\n"), 12) == 12);
  static const char msg[] = "\033[?25l\033[96mScreen only\033[";
  CHECK(call(4, fd, PTR(msg), sizeof msg - 1) == sizeof msg - 1);
  CHECK(call(3, fd, PTR(b), 1) == -9 && call(54, fd, 0x4602, PTR(info)) == -25);
  CHECK(!call(6, fd, 0, 0));
  // Deliberately leave the cursor hidden, parser partial and graphics on.
  return 0;
}

__asm__(".global _start\n"
        "_start:\n"
        "  call check_display\n"
        "  movl %eax, %ebx\n"
        "  movl $1, %eax\n"
        "  int $0x80\n");
