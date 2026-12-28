// SPDX-License-Identifier: GPL-3.0-only
// Run "linux :cwd /ram" after "cd /ram". Check "pwd" again after exit.
typedef unsigned u32;
#define PTR(p) ((u32)(p))
#define CHECK(x) do { if (!(x)) return __LINE__; } while (0)
#define CHDIR(p) call(12, PTR(p), 0, 0)
#define STAT(p) call(106, PTR(p), PTR(st), 0)
#define DIR ".xos-cwd-test"

static inline int call(int nr, u32 a, u32 b, u32 c) {
  __asm__ volatile("int $0x80" : "+a"(nr) : "b"(a), "c"(b), "d"(c) : "cc", "memory");
  return nr;
}

static int same(const char *a, const char *b) {
  while (*a && *a == *b) { ++a; ++b; }
  return *a == *b;
}

static int here(const char *path) {
  char buf[32];
  unsigned size = 1;
  while (path[size-1]) ++size;
  if (size >= sizeof buf) return 0;
  // Exact fit must include the NUL and leave the byte after it alone.
  buf[size-1] = buf[size] = '!';
  return call(183, PTR(buf), size, 0) == (int)size && !buf[size-1] &&
         buf[size] == '!' && same(buf, path);
}

int check_cwd(int argc, char **argv) {
  u32 st[16];
  CHECK(argc == 2 && same(argv[1], "/ram"));
  CHECK(here(argv[1]));
  CHECK(call(183, PTR(st), 4, 0) == -34);
  CHECK(call(183, 0, 5, 0) == -14);
  CHECK(CHDIR(0) == -14);
  CHECK(CHDIR("") == -2);
  CHECK(here("/ram"));

  // Refuse to reuse a directory, even after a failed earlier run.
  CHECK(!call(39, PTR(DIR), 0700, 0));
  CHECK(!CHDIR("./" DIR));
  CHECK(here("/ram/" DIR));
  int fd = call(5, PTR("./msg"), 0xc2, 0600); // O_RDWR | O_CREAT | O_EXCL
  CHECK(fd == 3);
  CHECK(call(4, fd, PTR("cwd"), 3) == 3);
  CHECK(!call(6, fd, 0, 0));
  CHECK(!STAT("../" DIR "/msg") && st[5] == 3);
  CHECK(!STAT("/ram/" DIR "/msg") && st[5] == 3);
  CHECK(CHDIR("missing/..") == -2);
  CHECK(CHDIR("msg/..") == -20);
  CHECK(CHDIR("msg") == -20);
  CHECK(here("/ram/" DIR));
  CHECK(!call(10, PTR("msg"), 0, 0));
  CHECK(STAT("./msg") == -2);
  CHECK(!CHDIR("..") && here("/ram"));
  CHECK(!call(40, PTR(DIR), 0, 0));
  CHECK(!CHDIR("/dev") && here("/dev"));
  CHECK(call(4, 1, PTR("i386 cwd OK\n"), 12) == 12);
  return 0;
}

__asm__(".global _start\n"
        "_start:\n"
        "  movl %esp, %edx\n"
        "  subl $8, %esp\n"
        "  leal 4(%edx), %eax\n"
        "  pushl %eax\n"
        "  pushl (%edx)\n"
        "  call check_cwd\n"
        "  movl %eax, %ebx\n"
        "  movl $1, %eax\n"
        "  int $0x80\n");
