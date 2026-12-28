// SPDX-License-Identifier: GPL-3.0-only
// Raw Linux i386 pread64/pwrite64. The same ELF runs in a private
// directory on Linux and XilianOS. See Linux v6.12 fs/read_write.c.
typedef unsigned u32;
enum { CREATE_EXCL_RW = 0xc2, DIRECTORY = 0x10000, APPEND = 0x400, SETFL = 4 };
#define PTR(p) ((u32)(p))
#define CHECK(x) do { if (!(x)) return __LINE__; } while (0)
#define NAME ".xos-position"
#define PREAD(fd,p,n,lo,hi) call(180,fd,PTR(p),n,lo,hi)
#define PWRITE(fd,p,n,lo,hi) call(181,fd,PTR(p),n,lo,hi)
#define OPEN(flags) call(5,PTR(NAME),flags,0600,0,0)
#define CLOSE(fd) call(6,fd,0,0,0,0)
#define TELL(fd) call(19,fd,0,1,0,0)
#define SAY(text) CHECK(call(4,1,PTR(text),sizeof(text)-1,0,0) == (int)sizeof(text)-1)

static inline int call(int nr, u32 a, u32 b, u32 c, u32 lo, u32 hi) {
  __asm__ volatile("int $0x80" : "+a"(nr)
                   : "b"(a), "c"(b), "d"(c), "S"(lo), "D"(hi) : "cc", "memory");
  return nr;
}

static int same(const char *p, const char *expected, unsigned n) {
  for (unsigned i = 0; i < n; ++i)
    if (p[i] != expected[i]) return 0;
  return 1;
}

int check_positioned(int argc, char **argv) {
  char data[12];
  CHECK(argc == 2 && argv[1][0] == '/');
  int rc = PREAD(-1, data, 1, 0, 0);
  if (rc == -38) {
    CHECK(PWRITE(-1, "x", 1, 0, 0) == -38);
    SAY("i386 positioned ENOSYS\n");
    return 77;
  }
  CHECK(rc == -9 && PWRITE(-1, "x", 1, 0, 0) == -9);
  CHECK(PREAD(-1, data, 1, 0, ~0u) == -22);
  CHECK(!call(12, PTR(argv[1]), 0, 0, 0, 0));
  int fd = OPEN(CREATE_EXCL_RW);
  CHECK(fd >= 3 && call(4, fd, PTR("abcdef"), 6, 0, 0) == 6);
  int alias = call(41, fd, 0, 0, 0, 0);
  CHECK(alias >= 3 && call(19, alias, 1, 0, 0, 0) == 1);
  CHECK(PREAD(alias, data, 3, 2, 0) == 3 && same(data, "cde", 3));
  CHECK(PWRITE(fd, "XY", 2, 2, 0) == 2 && TELL(alias) == 1 && TELL(fd) == 1);
  CHECK(call(3, alias, PTR(data), 2, 0, 0) == 2 && same(data, "bX", 2));
  CHECK(TELL(fd) == 3 && !PREAD(fd, 0, 0, 0, 0) && !PWRITE(fd, 0, 0, 0, 0));
  CHECK(PREAD(alias, 0, 1, 0, 0) == -14 && PWRITE(fd, 0, 1, 0, 0) == -14);
  CHECK(PWRITE(fd, "!", 1, 1, 0x80000000u) == -22 && TELL(alias) == 3);

  // Linux applies O_APPEND even to pwrite64. The offset is validated
  // before appending, but neither operation moves the shared cursor.
  CHECK(!call(55, alias, SETFL, APPEND, 0, 0));
  CHECK(PWRITE(fd, "!", 1, 0, 0) == 1 && PWRITE(alias, "?", 1, 2, 1) == 1);
  CHECK(PREAD(fd, data, sizeof data, 0, 0) == 8 && same(data, "abXYef!?", 8));
  CHECK(!PREAD(alias, data, 1, 2, 1) && !PREAD(fd, data, 1, 0x80000000u, 0));
  CHECK(PREAD(fd, data, 2, ~0u, 0x7fffffffu) == -22);
  CHECK(PWRITE(fd, "xx", 2, ~0u, 0x7fffffffu) == -22);
  CHECK(TELL(alias) == 3 && !call(55, fd, SETFL, 0, 0, 0));

  int rd = OPEN(0), wr = OPEN(1);
  CHECK(rd >= 3 && wr >= 3);
  CHECK(PREAD(wr, data, 1, 0, 0) == -9 && PWRITE(rd, "x", 1, 0, 0) == -9);
  CHECK(PWRITE(wr, "B", 1, 4097, 0) == 1);
  CHECK(PREAD(rd, data, sizeof data, 4095, 0) == 3 && same(data, "\0\0B", 3));
  CHECK(!TELL(rd) && !TELL(wr) && TELL(fd) == 3);
  CHECK(!CLOSE(wr) && !CLOSE(rd));
  int dir = call(5, PTR("."), DIRECTORY, 0, 0, 0);
  CHECK(dir >= 3 && PREAD(dir, data, 1, 0, 0) == -21);
  CHECK(PWRITE(dir, "x", 1, 0, 0) == -9 && !CLOSE(dir));

  // Unlink, recreate the name and reuse the descriptor number. The
  // surviving alias must still refer to the original open description.
  CHECK(!call(10, PTR(NAME), 0, 0, 0, 0) && !CLOSE(fd));
  int fresh = OPEN(CREATE_EXCL_RW);
  CHECK(fresh >= 3 && PWRITE(alias, "Q", 1, 3, 0) == 1);
  CHECK(TELL(alias) == 3 && call(3, alias, PTR(data), 1, 0, 0) == 1 && data[0] == 'Q');
  CHECK(!PREAD(fresh, data, 1, 0, 0) && !TELL(fresh));
  CHECK(!CLOSE(alias) && PREAD(alias, data, 1, 0, 0) == -9);
  CHECK(!CLOSE(fresh) && !call(10, PTR(NAME), 0, 0, 0, 0));
  SAY("i386 positioned OK\n");
  return 0;
}

__asm__(".global _start\n"
        "_start:\n"
        "  movl %esp, %edx\n"
        "  subl $8, %esp\n"
        "  leal 4(%edx), %eax\n"
        "  pushl %eax\n"
        "  pushl (%edx)\n"
        "  call check_positioned\n"
        "  movl %eax, %ebx\n"
        "  movl $1, %eax\n"
        "  int $0x80\n");
