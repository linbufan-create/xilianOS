// SPDX-License-Identifier: GPL-3.0-only
// Linux v6.12 arch/x86/entry/syscalls/syscall_32.tbl and kernel/sys.c.
// Start with umask 0022 and a private, empty directory as argv[1].
typedef unsigned u32;
enum { DIRECTORY = 0x10000, CREATE_RW = 0x42, EXCL = 0x80, TRUNC = 0x200,
       REMOVEDIR = 0x200 };
#define PTR(p) ((u32)(p))
#define CHECK(x) do { if (!(x)) return __LINE__; } while (0)
#define MASK(m) call(60, m, 0, 0, 0)
#define CLOSE(fd) call(6, fd, 0, 0, 0)
#define NAME ".xos-umask"
#define SAY(text) CHECK(call(4, 1, PTR(text), sizeof(text)-1, 0) == (int)sizeof(text)-1)

static inline int call(int nr, u32 a, u32 b, u32 c, u32 d) {
  __asm__ volatile("int $0x80" : "+a"(nr) : "b"(a), "c"(b), "d"(c), "S"(d) : "cc", "memory");
  return nr;
}

static int file_mode(unsigned fd, u32 mode) {
  u32 st[24];
  return !call(197, fd, PTR(st), 0, 0) && st[4] == (0100000 | mode);
}

int check_umask(int argc, char **argv) {
  CHECK(argc == 2 && argv[1][0] == '/');
  int initial = MASK(0022);
  if (initial == -38) {
    SAY("i386 umask ENOSYS\n");
    return 77;
  }
  CHECK(initial == 0022);
  int dir = call(5, PTR(argv[1]), DIRECTORY, 0, 0);
  CHECK(dir >= 3 && !call(12, PTR(argv[1]), 0, 0, 0));

  int fd = call(5, PTR(NAME), CREATE_RW | EXCL, 0666, 0);
  CHECK(fd >= 3 && file_mode(fd, 0644));
  CHECK(MASK(~0u) == 0022);
  CHECK(call(295, dir, PTR(NAME), CREATE_RW | EXCL, 0) == -17);
  int same = call(295, dir, PTR(NAME), CREATE_RW | TRUNC, 0);
  CHECK(same >= 3 && file_mode(same, 0644) && !CLOSE(same));
  CHECK(!call(10, PTR(NAME), 0, 0, 0));

  // The same name now identifies a new file. The old open descriptor
  // keeps its original mode even after unlink, recreation and mask changes.
  int next = call(295, dir, PTR(NAME), CREATE_RW | EXCL, 0777);
  CHECK(next >= 3 && file_mode(next, 0) && file_mode(fd, 0644));
  CHECK(!CLOSE(next) && !CLOSE(fd) && !call(301, dir, PTR(NAME), 0, 0));
  CHECK(MASK(0) == 0777);
  fd = call(5, PTR(NAME), CREATE_RW | EXCL, 0666, 0);
  CHECK(fd >= 3 && file_mode(fd, 0666) && !CLOSE(fd));
  CHECK(!call(10, PTR(NAME), 0, 0, 0));

  u32 st[24];
  CHECK(!call(39, PTR(NAME), 0777, 0, 0));
  CHECK(MASK(0027) == 0);
  CHECK(call(296, dir, PTR(NAME), 0, 0) == -17);
  CHECK(!call(195, PTR(NAME), PTR(st), 0, 0) && st[4] == 0040777);
  CHECK(!call(40, PTR(NAME), 0, 0, 0));
  CHECK(!call(296, dir, PTR(NAME), 0777, 0));
  CHECK(!call(300, dir, PTR(NAME), PTR(st), 0) && st[4] == 0040750);
  CHECK(!call(301, dir, PTR(NAME), REMOVEDIR, 0) && !CLOSE(dir));
  // Leave a restrictive mask behind. The next Linux launch must see 0022.
  CHECK(MASK(0777) == 0027);
  SAY("i386 umask OK\n");
  return 0;
}

__asm__(".global _start\n"
        "_start:\n"
        "  movl %esp, %edx\n"
        "  subl $8, %esp\n"
        "  leal 4(%edx), %eax\n"
        "  pushl %eax\n"
        "  pushl (%edx)\n"
        "  call check_umask\n"
        "  movl %eax, %ebx\n"
        "  movl $1, %eax\n"
        "  int $0x80\n");
