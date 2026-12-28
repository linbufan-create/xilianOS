// SPDX-License-Identifier: GPL-3.0-only
// Freestanding Linux i386 fchdir probe. Pass a private canonical directory.
// Linux v6.12 arch/x86/entry/syscalls/syscall_32.tbl and fs/open.c.
typedef unsigned u32;
enum { CWD = -100, DIRECTORY = 0x10000, CREATE_EXCL_RW = 0xc2 };
#define PTR(p) ((u32)(p))
#define CHECK(x) do { if (!(x)) return __LINE__; } while (0)
#define DIR ".xos-fchdir"
#define CLOSE(fd) call(6, fd, 0, 0, 0)
#define FCHDIR(fd) call(133, fd, 0, 0, 0)
#define OPENAT(fd,p,f) call(295, fd, PTR(p), f, 0600)
#define STATAT(fd,p,b) call(300, fd, PTR(p), PTR(b), 0)

static inline int call(int nr, u32 a, u32 b, u32 c, u32 d) {
  __asm__ volatile("int $0x80" : "+a"(nr) : "b"(a), "c"(b), "d"(c), "S"(d) : "cc", "memory");
  return nr;
}

static int here(const char *root, const char *suffix) {
  char buf[260];
  int len = call(183, PTR(buf), sizeof buf, 0, 0);
  if (len <= 0 || len > (int)sizeof buf || buf[len-1]) return 0;
  unsigned i = 0;
  while (*root) if (buf[i++] != *root++) return 0;
  while (*suffix) if (buf[i++] != *suffix++) return 0;
  return i + 1 == (unsigned)len;
}

int check_fchdir(int argc, char **argv) {
  u32 local[24], remote[24];
  CHECK(argc == 2 && argv[1][0] == '/');
  const char *root = argv[1];
  int parent = call(5, PTR(root), DIRECTORY, 0, 0);
  CHECK(parent >= 3);
  int rc = FCHDIR(parent);
  if (rc == -38) {
    CHECK(!CLOSE(parent) && FCHDIR(parent) == -38 && FCHDIR(CWD) == -38);
    CHECK(call(4, 1, PTR("i386 fchdir ENOSYS\n"), 19, 0) == 19);
    return 77;
  }
  CHECK(!rc && here(root, ""));
  CHECK(FCHDIR(CWD) == -9 && FCHDIR(-1) == -9 && here(root, ""));
  CHECK(!call(296, CWD, PTR(DIR), 0700, 0));
  int first = OPENAT(parent, DIR "/", 0);
  CHECK(first >= 3);
  int alias = call(41, first, 0, 0, 0);
  CHECK(alias >= 3 && !CLOSE(first));
  CHECK(FCHDIR(first) == -9 && here(root, ""));
  CHECK(!FCHDIR(alias) && here(root, "/" DIR));
  CHECK(!CLOSE(alias) && FCHDIR(alias) == -9);

  // Use the released fd for a file. A failed change must leave the
  // previous cwd intact even though the last directory fd has closed.
  int file = OPENAT(CWD, "item", CREATE_EXCL_RW);
  CHECK(file == first && FCHDIR(file) == -20 && here(root, "/" DIR));
  CHECK(!STATAT(CWD, "item", local) && !STATAT(parent, DIR "/item", remote));
  CHECK(local[22] == remote[22] && local[23] == remote[23]);
  CHECK(STATAT(parent, "item", remote) == -2);
  CHECK(!FCHDIR(parent) && here(root, ""));
  CHECK(STATAT(CWD, "item", remote) == -2 && !STATAT(CWD, DIR "/item", remote));

  // Rebind the same descriptor twice, to the child then the parent.
  int child = OPENAT(CWD, DIR, DIRECTORY);
  CHECK(child >= 3 && call(63, child, file, 0, 0) == file && !CLOSE(child));
  CHECK(!FCHDIR(file) && here(root, "/" DIR));
  CHECK(!call(301, CWD, PTR("item"), 0, 0));
  CHECK(call(63, parent, file, 0, 0) == file && !CLOSE(parent));
  CHECK(!FCHDIR(file) && !CLOSE(file) && here(root, ""));
  CHECK(!call(301, CWD, PTR(DIR), 0x200, 0));
  CHECK(call(4, 1, PTR("i386 fchdir OK\n"), 15, 0) == 15);
  return 0;
}

__asm__(".global _start\n"
        "_start:\n"
        "  movl %esp, %edx\n"
        "  subl $8, %esp\n"
        "  leal 4(%edx), %eax\n"
        "  pushl %eax\n"
        "  pushl (%edx)\n"
        "  call check_fchdir\n"
        "  movl %eax, %ebx\n"
        "  movl $1, %eax\n"
        "  int $0x80\n");
