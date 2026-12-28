// SPDX-License-Identifier: GPL-3.0-only
// One freestanding Linux i386 probe for both kernels and a Linux reference.
// Linux drivers/char/mem.c and arch/x86/include/uapi/asm/stat.h.
typedef unsigned u32;
typedef unsigned char u8;
struct vec { u8 *data; u32 size; };
#define PTR(x) ((u32)(x))
#define CHECK(x) do { if (!(x)) return __LINE__; } while (0)
#define IO(nr,a,b,c) call(nr,a,b,c,0,0)

static inline int call(int nr, u32 a, u32 b, u32 c, u32 d, u32 e) {
  __asm__ volatile("int $0x80" : "+a"(nr)
                   : "b"(a), "c"(b), "d"(c), "S"(d), "D"(e) : "cc", "memory");
  return nr;
}

static u8 data[8194];

static int device(const char *path, unsigned minor) {
  int sink = minor == 3, full = minor == 7;
  u32 st[24], file[24];
  CHECK(!IO(33, PTR(path), 6, 0));
  CHECK(IO(5, PTR(path), 0x10000, 0) == -20);
  int fd = IO(5, PTR(path), 2, 0);
  CHECK(fd >= 3);
  CHECK(!IO(195, PTR(path), PTR(st), 0) && !IO(197, fd, PTR(file), 0));
  CHECK(st[4] == 0020666 && !st[11] && !st[12] && st[8] == 0x100 + minor);
  CHECK(st[22] == file[22] && st[4] == file[4] && st[8] == file[8]);
  CHECK(!IO(106, PTR(path), PTR(st), 0) && !IO(108, fd, PTR(file), 0));
  CHECK(st[1] == file[1] && st[4] == file[4] && st[4] == 0x100 + minor);
  CHECK((st[2] & 0xffff) == 0020666 && !st[5]);

  // Device reads ignore st_size. Check both sides of an unaligned buffer.
  for (unsigned i = 0; i < sizeof data; ++i) data[i] = 0x7b;
  CHECK(IO(3, fd, PTR(data+1), 8192) == (sink ? 0 : 8192));
  CHECK(data[0] == 0x7b && data[8193] == 0x7b);
  for (unsigned i = 1; i <= 8192; ++i) CHECK(data[i] == (sink ? 0x7b : 0));
  CHECK(IO(4, fd, PTR(data), 8192) == (full ? -28 : 8192));
  CHECK(IO(4, fd, PTR(data), 0) == (full ? -28 : 0));
  CHECK(!IO(19, fd, -2, 0) && !IO(19, fd, 0, 1) && !IO(19, fd, 100, 2));
  CHECK(!IO(19, fd, 1, 3) && !IO(19, fd, 1, 4) && IO(19, fd, 0, 5) == -22);
  CHECK(call(180, fd, PTR(data), 1, 42, 1) == !sink);
  CHECK(data[0] == (sink ? 0x7b : 0));
  CHECK(call(181, fd, PTR(data), 1, 42, 1) == (full ? -28 : 1));
  CHECK(!IO(55, fd, 4, 1024));
  struct vec v[2] = {{data, 1}, {data + 8193, 1}};
  CHECK(IO(146, fd, PTR(v), 2) == (full ? -28 : 2));
  CHECK(IO(145, fd, PTR(v), 2) == (sink ? 0 : 2));
  CHECK(data[8193] == (sink ? 0x7b : 0));
  CHECK(!IO(19, fd, 0, 1) && !IO(6, fd, 0, 0));

  int wr = IO(5, PTR(path), 1, 0);
  CHECK(wr >= 3 && IO(3, wr, PTR(data), 1) == -9);
  CHECK(IO(4, wr, PTR(data), 8192) == (full ? -28 : 8192) && !IO(6, wr, 0, 0));
  int rd = IO(5, PTR(path), 0, 0);
  CHECK(rd >= 3 && IO(4, rd, PTR(data), 1) == -9 && !IO(6, rd, 0, 0));
  return 0;
}

int check_devices(void) {
  int rc = device("/dev/null", 3);
  if (!rc) rc = device("/dev/zero", 5);
  if (!rc) rc = device("/dev/full", 7);
  if (rc) return rc;
  static const char ok[] = "i386 devices OK\n";
  CHECK(IO(4, 1, PTR(ok), sizeof ok - 1) == (int)sizeof ok - 1);
  return 0;
}

__asm__(".global _start\n"
        "_start:\n"
        "  call check_devices\n"
        "  movl %eax, %ebx\n"
        "  movl $1, %eax\n"
        "  int $0x80\n");
