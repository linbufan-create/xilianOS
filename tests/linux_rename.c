// SPDX-License-Identifier: GPL-3.0-only
// Standalone Linux i386 probe. Work only inside a freshly created directory.
typedef unsigned u32;
#define PTR(s) ((u32)(s))
#define CHECK(x) do { if (!(x)) return __LINE__; } while (0)
#define DIR ".xos-rename"
#define SRC DIR "/stage"
#define DST DIR "/db/desc"
#define RENAME(a,b) call(38, PTR(a), PTR(b), 0)
#define STAT(name,buf) call(195, PTR(name), PTR(buf), 0)
#define FSTAT(fd,buf) call(197, fd, PTR(buf), 0)
#define CLOSE(fd) call(6, fd, 0, 0)

static inline int call(int nr, u32 a, u32 b, u32 c) {
  __asm__ volatile("int $0x80" : "+a"(nr) : "b"(a), "c"(b), "d"(c) : "cc", "memory");
  return nr;
}

// The i386 stat64 inode is the final 64-bit field. Compare both words.
static int same_inode(const u32 *x, const u32 *y) {
  return x[22] == y[22] && x[23] == y[23];
}

int check_rename(int argc, char **argv) {
  u32 fresh[24], old[24], st[24];
  char bytes[3];
  CHECK(argc == 2 && !call(12, PTR(argv[1]), 0, 0));
  CHECK(!call(39, PTR(DIR), 0700, 0));
  CHECK(!call(39, PTR(DIR "/db"), 0700, 0));
  int src = call(5, PTR(SRC), 0xc2, 0600); // O_RDWR | O_CREAT | O_EXCL
  CHECK(src >= 3 && call(4, src, PTR("new"), 3) == 3);
  int dst = call(5, PTR(DST), 0xc2, 0600);
  CHECK(dst >= 3 && call(4, dst, PTR("old"), 3) == 3);
  int alias = call(41, dst, 0, 0);
  CHECK(alias >= 3 && !FSTAT(src, fresh) && !FSTAT(dst, old) && !same_inode(fresh, old));
  CHECK(RENAME(0, DST) == -14 && RENAME(SRC, 0) == -14);
  CHECK(RENAME(SRC, DIR "/missing/../db/desc") == -2);
  CHECK(RENAME(SRC, DIR "/db") == -21);
  CHECK(!RENAME(SRC, SRC) && !STAT(SRC, st) && same_inode(st, fresh));
  CHECK(!STAT(DST, st) && same_inode(st, old));

  CHECK(!RENAME(SRC, DST) && STAT(SRC, st) == -2);
  CHECK(!STAT(DST, st) && same_inode(st, fresh) && st[5] == 1);
  CHECK(!FSTAT(src, st) && same_inode(st, fresh) && st[5] == 1);
  CHECK(!FSTAT(alias, st) && same_inode(st, old) && !st[5]);
  CHECK(!call(19, dst, 0, 0) && !CLOSE(dst));
  CHECK(call(3, alias, PTR(bytes), 3) == 3);
  CHECK(bytes[0] == 'o' && bytes[1] == 'l' && bytes[2] == 'd');
  CHECK(!CLOSE(alias) && !CLOSE(src));
  CHECK(!RENAME(DST, SRC) && STAT(DST, st) == -2);
  int moved = call(5, PTR(SRC), 0, 0);
  CHECK(moved >= 3 && call(3, moved, PTR(bytes), 3) == 3);
  CHECK(bytes[0] == 'n' && bytes[1] == 'e' && bytes[2] == 'w');
  CHECK(!CLOSE(moved) && !call(10, PTR(SRC), 0, 0));
  CHECK(!call(40, PTR(DIR "/db"), 0, 0) && !call(40, PTR(DIR), 0, 0));
  CHECK(call(4, 1, PTR("i386 rename OK\n"), 15) == 15);
  return 0;
}

__asm__(".global _start\n"
        "_start:\n"
        "  movl %esp, %edx\n"
        "  subl $8, %esp\n"
        "  leal 4(%edx), %eax\n"
        "  pushl %eax\n"
        "  pushl (%edx)\n"
        "  call check_rename\n"
        "  movl %eax, %ebx\n"
        "  movl $1, %eax\n"
        "  int $0x80\n");
