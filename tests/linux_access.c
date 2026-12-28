// SPDX-License-Identifier: GPL-3.0-only
// Linux v6.12 arch/x86/entry/syscalls/syscall_32.tbl and fs/open.c.
// Run the same freestanding i386 image in a private directory on both kernels.
typedef unsigned u32;
enum { CWD = -100, DIRECTORY = 0x10000, CREATE_EXCL_RW = 0xc2,
       NOFOLLOW = 0x100, EFFECTIVE = 0x200, EMPTY = 0x1000,
       F_OK = 0, X_OK = 1, W_OK = 2, R_OK = 4 };
#define PTR(p) ((u32)(p))
#define CHECK(x) do { if (!(x)) return __LINE__; } while (0)
#define NAME ".xos-access"
#define ACCESS(p,m) call(33, PTR(p), m, 0, 0)
#define AT(fd,p,m) call(307, fd, PTR(p), m, ~0u)
#define AT2(fd,p,m,f) call(439, fd, PTR(p), m, f)
#define CLOSE(fd) call(6, fd, 0, 0, 0)

static inline int call(int nr, u32 a, u32 b, u32 c, u32 d) {
  __asm__ volatile("int $0x80" : "+a"(nr) : "b"(a), "c"(b), "d"(c), "S"(d) : "cc", "memory");
  return nr;
}

int check_access(int argc, char **argv) {
  CHECK(argc == 2 && argv[1][0] == '/');
  const char *root = argv[1];
  int rc = ACCESS(root, F_OK);
  if (rc == -38) {
    CHECK(AT(CWD, root, F_OK) == -38 && AT2(CWD, root, F_OK, 0) == -38);
    CHECK(call(4, 1, PTR("i386 access ENOSYS\n"), 19, 0) == 19);
    return 77;
  }
  CHECK(!rc && !ACCESS(root, R_OK | W_OK | X_OK));
  CHECK(!AT(-1, root, X_OK) && !AT2(-1, root, W_OK, EFFECTIVE | NOFOLLOW));
  CHECK(AT(-1, NAME, F_OK) == -9 && AT2(-1, "", F_OK, EMPTY) == -9);
  CHECK(ACCESS("", F_OK) == -2 && ACCESS(0, F_OK) == -14);
  CHECK(ACCESS(0, 8) == -22 && AT2(-1, 0, 0, 0x400) == -22);
  CHECK(AT2(CWD, 0, F_OK, 0) == -14 && AT(CWD, root, ~0u) == -22);
  CHECK(AT2(CWD, root, F_OK, 0x400) == -22 && AT2(CWD, root, 8, EMPTY) == -22);

  int dir = call(5, PTR(root), DIRECTORY, 0, 0);
  CHECK(dir >= 3);
  int alias = call(41, dir, 0, 0, 0);
  CHECK(alias >= 3 && !CLOSE(dir));
  CHECK(AT(dir, ".", F_OK) == -9 && !AT(alias, ".", X_OK));
  CHECK(AT2(alias, NAME, F_OK, EMPTY) == -2);
  int fd = call(295, alias, PTR(NAME), CREATE_EXCL_RW, 0600);
  CHECK(fd >= 3 && !AT(alias, NAME, R_OK | W_OK));
  CHECK(AT2(alias, NAME, R_OK | X_OK, EFFECTIVE) == -13);
  CHECK(AT(alias, NAME "/", F_OK) == -20 && AT2(fd, ".", F_OK, 0) == -20);
  CHECK(!AT2(fd, root, X_OK, 0) && AT(fd, "", F_OK) == -2);
  CHECK(AT2(fd, 0, F_OK, EMPTY) == -14);
  CHECK(AT2(fd, "", F_OK, 0) == -2 && !AT2(fd, "", R_OK, EMPTY | NOFOLLOW | EFFECTIVE));
  CHECK(!call(12, PTR(root), 0, 0, 0));
  CHECK(!AT2(CWD, "", X_OK, EMPTY) && !ACCESS(NAME, R_OK | W_OK));
  CHECK(ACCESS(NAME, X_OK) == -13 && AT(CWD, NAME "/..", F_OK) == -20);
  CHECK(!call(301, alias, PTR(NAME), 0, 0) && ACCESS(NAME, F_OK) == -2);

  // Reuse the pathname with a new mode. The unlinked descriptor still
  // describes the old object, even after the directory alias is closed.
  int next = call(295, CWD, PTR(NAME), CREATE_EXCL_RW, 0500);
  CHECK(next >= 3 && !CLOSE(alias) && !ACCESS(NAME, X_OK));
  CHECK(!AT2(next, "", X_OK, EMPTY) && AT2(fd, "", X_OK, EMPTY) == -13);
  // Linux root can override a missing write bit. On the unprivileged
  // path even the O_RDWR descriptor must report the new inode as 0500.
  if (call(199, 0, 0, 0, 0) != 0) {
    CHECK(ACCESS(NAME, W_OK) == -13 && AT2(next, "", R_OK | W_OK, EMPTY) == -13);
  }
  CHECK(!AT2(fd, "", W_OK, EMPTY) && !CLOSE(fd));
  CHECK(AT2(fd, "", F_OK, EMPTY) == -9 && !CLOSE(next));
  CHECK(!call(301, CWD, PTR(NAME), 0, 0));
  CHECK(call(4, 1, PTR("i386 access OK\n"), 15, 0) == 15);
  return 0;
}

__asm__(".global _start\n"
        "_start:\n"
        "  movl %esp, %edx\n"
        "  subl $8, %esp\n"
        "  leal 4(%edx), %eax\n"
        "  pushl %eax\n"
        "  pushl (%edx)\n"
        "  call check_access\n"
        "  movl %eax, %ebx\n"
        "  movl $1, %eax\n"
        "  int $0x80\n");
