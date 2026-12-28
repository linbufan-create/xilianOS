// SPDX-License-Identifier: GPL-3.0-only
// Linux v6.12 fs/open.c and arch/x86/entry/syscalls/syscall_32.tbl.
// Run in a fresh private directory on Linux and XilianOS.
typedef unsigned u32;
enum { CWD = -100, DIRECTORY = 0x10000, CREATE_EXCL_RW = 0xc2, REMOVEDIR = 0x200 };
#define PTR(p) ((u32)(p))
#define CHECK(x) do { if (!(x)) return __LINE__; } while (0)
#define DIR ".xos-chmod"
#define ITEM DIR "/item"
#define CHMOD(p,m) call(15, PTR(p), m, 0, 0)
#define FCHMOD(fd,m) call(94, fd, m, 0, 0)
// Raw fchmodat is a three-argument syscall. A fourth register is ignored.
#define AT(fd,p,m) call(306, fd, PTR(p), m, ~0u)
#define CLOSE(fd) call(6, fd, 0, 0, 0)
#define SAY(text) CHECK(call(4, 1, PTR(text), sizeof(text)-1, 0) == (int)sizeof(text)-1)

static inline int call(int nr, u32 a, u32 b, u32 c, u32 d) {
  __asm__ volatile("int $0x80" : "+a"(nr) : "b"(a), "c"(b), "d"(c), "S"(d) : "cc", "memory");
  return nr;
}

// Directory link counts depend on the backing filesystem.
static int directory_mode(unsigned fd, u32 mode) {
  u32 st[24];
  return !call(197, fd, PTR(st), 0, 0) && st[4] == (0040000 | mode);
}

static int match(unsigned fd, u32 mode, u32 links) {
  u32 st[24];
  return !call(197, fd, PTR(st), 0, 0) && st[4] == mode && st[5] == links;
}

int check_chmod(int argc, char **argv) {
  CHECK(argc == 2 && argv[1][0] == '/');
  int rc = CHMOD(0, 0);
  if (rc == -38) {
    CHECK(FCHMOD(-1, 0) == -38 && AT(-1, 0, 0) == -38);
    SAY("i386 chmod ENOSYS\n");
    return 77;
  }
  CHECK(rc == -14 && FCHMOD(-1, 0) == -9 && AT(CWD, 0, 0) == -14);
  CHECK(!call(12, PTR(argv[1]), 0, 0, 0));
  CHECK(AT(-1, DIR, 0) == -9 && CHMOD("", 0) == -2);
  CHECK(!call(39, PTR(DIR), 0700, 0, 0));
  int dir = call(5, PTR(DIR), DIRECTORY, 0, 0);
  CHECK(dir >= 3 && !CHMOD(DIR "/", 0711) && directory_mode(dir, 0711));
  CHECK(!FCHMOD(dir, 0700) && directory_mode(dir, 0700));

  int fd = call(295, dir, PTR("item"), CREATE_EXCL_RW, 0600);
  CHECK(fd >= 3);
  int alias = call(41, fd, 0, 0, 0);
  CHECK(alias >= 3 && !CLOSE(fd) && FCHMOD(fd, 0) == -9);
  CHECK(AT(alias, ".", 0) == -20 && CHMOD(ITEM "/", 0) == -20);
  // libalpm copies st_mode, including the original file's type bits.
  CHECK(call(60, 0777, 0, 0, 0) >= 0 && !FCHMOD(alias, 0100755));
  CHECK(match(alias, 0100755, 1) && !call(33, PTR(ITEM), 1, 0, 0));
  CHECK(!AT(dir, "item", 0600) && match(alias, 0100600, 1));
  CHECK(call(33, PTR(ITEM), 1, 0, 0) == -13 && !CHMOD(ITEM, 0500));
  CHECK(match(alias, 0100500, 1) && !call(301, dir, PTR("item"), 0, 0));
  CHECK(AT(dir, "item", 0700) == -2);
  // The old descriptor must never act on a replacement at the same path.
  int fresh = call(295, dir, PTR("item"), CREATE_EXCL_RW, 0777);
  CHECK(fresh >= 3 && !FCHMOD(alias, 0711));
  CHECK(match(alias, 0100711, 0) && match(fresh, 0100000, 1));
  CHECK(!AT(CWD, ITEM, 0644) && match(fresh, 0100644, 1));
  CHECK(match(alias, 0100711, 0) && !CLOSE(fresh) && !CLOSE(alias));
  CHECK(!call(301, dir, PTR("item"), 0, 0) && !CLOSE(dir));
  CHECK(!call(301, CWD, PTR(DIR), REMOVEDIR, 0));
  SAY("i386 chmod OK\n");
  return 0;
}

__asm__(".global _start\n"
        "_start:\n"
        "  movl %esp, %edx\n"
        "  subl $8, %esp\n"
        "  leal 4(%edx), %eax\n"
        "  pushl %eax\n"
        "  pushl (%edx)\n"
        "  call check_chmod\n"
        "  movl %eax, %ebx\n"
        "  movl $1, %eax\n"
        "  int $0x80\n");
