// SPDX-License-Identifier: GPL-3.0-only
// Freestanding i386 directory-fd probe. Use an absolute, private test directory.
// Linux reference: arch/x86/entry/syscalls/syscall_32.tbl and linux/fcntl.h.
typedef unsigned u32;
enum { CWD = -100, BAD = -9, DIRECTORY = 0x10000, CREATE_EXCL_RW = 0xc2,
       NOFOLLOW = 0x100, REMOVEDIR = 0x200, EMPTY = 0x1000 };
#define PTR(p) ((u32)(p))
#define CHECK(x) do { if (!(x)) return __LINE__; } while (0)
#define DIR ".xos-at"
#define OPEN(d,p,f) call(295, d, PTR(p), f, 0600)
#define MKDIR(d,p) call(296, d, PTR(p), 0700, 0)
#define STAT(d,p,b,f) call(300, d, PTR(p), PTR(b), f)
#define DROP(d,p,f) call(301, d, PTR(p), f, 0)
#define MOVE(a,p,b,q) call(302, a, PTR(p), b, PTR(q))
#define CD(p) call(12, PTR(p), 0, 0, 0)
#define CLOSE(fd) call(6, fd, 0, 0, 0)

static inline int call(int nr, u32 a, u32 b, u32 c, u32 d) {
  __asm__ volatile("int $0x80" : "+a"(nr) : "b"(a), "c"(b), "d"(c), "S"(d) : "cc", "memory");
  return nr;
}

static int same_inode(const u32 *a, const u32 *b) {
  return a[0] == b[0] && a[1] == b[1] && a[22] == b[22] && a[23] == b[23];
}

int check_at(int argc, char **argv) {
  u32 base[24], st[24], original[24];
  char data[3];
  CHECK(argc == 2 && argv[1][0] == '/');
  CHECK(!CD(argv[1]));
  // Absolute paths ignore the supplied descriptor, including a bad fd.
  int root = OPEN(BAD, argv[1], DIRECTORY);
  // Report a legacy kernel only if every entry is absent. Never turn
  // a partial implementation or a different errno into a passing probe.
  if (root == -38) {
    CHECK(MKDIR(BAD, ".") == -38 && STAT(BAD, ".", st, 0) == -38);
    CHECK(DROP(BAD, ".", 0) == -38 && MOVE(BAD, ".", BAD, ".") == -38);
    CHECK(call(4, 1, PTR("i386 dirfd ENOSYS\n"), 18, 0) == 18);
    return 77;
  }
  CHECK(root >= 3 && !STAT(BAD, argv[1], base, NOFOLLOW));
  CHECK(!STAT(root, "", st, EMPTY) && same_inode(st, base));
  CHECK(!STAT(CWD, "", st, EMPTY) && same_inode(st, base));
  CHECK(STAT(BAD, "", st, EMPTY) == -9);
  CHECK(STAT(root, "", st, 0) == -2 && STAT(root, ".", st, 0x8000) == -22);
  CHECK(OPEN(BAD, "missing", 0) == -9 && MKDIR(BAD, DIR) == -9);
  CHECK(OPEN(root, 0, 0) == -14 && STAT(root, ".", 0, 0) == -14);
  CHECK(!MKDIR(CWD, DIR) && MKDIR(root, DIR) == -17);
  int first = OPEN(CWD, DIR, DIRECTORY);
  CHECK(first >= 3);
  int parent = call(41, first, 0, 0, 0);
  CHECK(parent >= 3 && !CLOSE(first));
  CHECK(!MKDIR(parent, "sub") && !CD(DIR "/sub"));
  CHECK(!STAT(parent, "..", st, 0) && same_inode(st, base));
  int sub = OPEN(CWD, ".", DIRECTORY);
  CHECK(sub >= 3 && !STAT(sub, "", st, EMPTY));
  CHECK(!STAT(parent, "sub", original, NOFOLLOW | EMPTY) && same_inode(original, st));
  CHECK(!CLOSE(root) && OPEN(root, ".", 0) == -9);

  // Reuse the released raw slot. A regular file must not inherit its old base.
  int src = OPEN(parent, "stage", CREATE_EXCL_RW);
  CHECK(src >= 3 && call(4, src, PTR("new"), 3, 0) == 3);
  CHECK(OPEN(src, "stage", 0) == -20 && MKDIR(src, "bad") == -20);
  CHECK(STAT(src, ".", st, 0) == -20 && DROP(src, "stage", 0) == -20);
  CHECK(!STAT(src, "", original, EMPTY) && original[11] == 3);
  CHECK(STAT(CWD, "stage", st, 0) == -2);
  CHECK(!STAT(CWD, "../stage", st, 0) && same_inode(original, st));
  int dst = OPEN(sub, "desc", CREATE_EXCL_RW);
  CHECK(dst >= 3 && call(4, dst, PTR("old"), 3, 0) == 3);
  CHECK(MOVE(BAD, "stage", sub, "desc") == -9);
  CHECK(MOVE(parent, "stage", BAD, "desc") == -9);
  CHECK(MOVE(parent, "stage", src, "desc") == -20);
  CHECK(MOVE(parent, "stage", sub, 0) == -14);
  CHECK(!STAT(parent, "stage", st, 0) && same_inode(original, st));
  CHECK(!STAT(sub, "desc", st, 0) && !same_inode(original, st));
  CHECK(!MOVE(parent, "stage", sub, "desc") && STAT(parent, "stage", st, 0) == -2);
  CHECK(!STAT(CWD, "desc", st, NOFOLLOW) && same_inode(original, st));
  CHECK(!STAT(dst, "", st, EMPTY) && !st[5] && !same_inode(original, st));
  CHECK(!call(19, dst, 0, 0, 0) && call(3, dst, PTR(data), 3, 0) == 3);
  CHECK(data[0] == 'o' && data[1] == 'l' && data[2] == 'd');
  CHECK(!CLOSE(dst) && !CD(argv[1]));
  CHECK(DROP(sub, "desc", 0x8000) == -22);
  // A type error takes precedence over the fact the target is open.
  CHECK(DROP(sub, "desc", REMOVEDIR) == -20);
  CHECK(!STAT(sub, "desc", st, 0) && same_inode(st, original));
  CHECK(!DROP(sub, "desc", 0) && !STAT(src, "", st, EMPTY) && !st[5]);
  CHECK(!CLOSE(src) && !CLOSE(sub));
  CHECK(DROP(parent, "sub", 0) == -21 && !DROP(parent, "sub", REMOVEDIR));
  CHECK(!CLOSE(parent) && !DROP(CWD, DIR, REMOVEDIR));
  // O_RDONLY on a directory must still supply a base without O_DIRECTORY.
  int plain = OPEN(BAD, argv[1], 0);
  CHECK(plain >= 3 && !MKDIR(plain, DIR));
  CHECK(!STAT(plain, DIR, st, 0) && (st[4] & 0170000) == 0040000);
  CHECK(!DROP(plain, DIR, REMOVEDIR) && !CLOSE(plain));
  CHECK(call(4, 1, PTR("i386 dirfd OK\n"), 14, 0) == 14);
  return 0;
}

__asm__(".global _start\n"
        "_start:\n"
        "  movl %esp, %edx\n"
        "  subl $8, %esp\n"
        "  leal 4(%edx), %eax\n"
        "  pushl %eax\n"
        "  pushl (%edx)\n"
        "  call check_at\n"
        "  movl %eax, %ebx\n"
        "  movl $1, %eax\n"
        "  int $0x80\n");
