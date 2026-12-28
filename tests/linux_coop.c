// SPDX-License-Identifier: GPL-3.0-only
// XilianOS cooperative i386 tasks. -h skips ordering and pipe-size assumptions.
#include "tools/tool.h"

#define CHECK(x) do { if (!(x)) fail(__LINE__); } while (0)
#define READ(fd,p,n) call(3,fd,PTR(p),n)
#define WRITE(fd,p,n) call(4,fd,PTR(p),n)
#define CLOSE(fd) call(6,fd,0,0)
#define YIELD() call(158,0,0,0)
enum { NONBLOCK = 0x800, FIONREAD = 0x541b, COUNT = 4096 + 123 };
static unsigned char data[5000];
static volatile u32 marker;

static _Noreturn void finish(int rc) {
  call(1, rc, 0, 0);
  __builtin_unreachable();
}

static void fail(unsigned line) {
  out("coop check ");
  number(line);
  out("\n");
  finish(1);
}

static void reap(int pid, int code) {
  int status = -1;
  CHECK(call(7, pid, PTR(&status), 0) == pid && status == (code << 8));
  CHECK(call(7, pid, 0, 0) == -10);
}

static void cwd(const char *expected) {
  char path[16];
  int n = call(183, PTR(path), sizeof path, 0);
  CHECK(n > 0 && n <= (int)sizeof path);
  for (int i = 0; i < n; ++i) {
    CHECK(path[i] == expected[i]);
    if (!path[i]) { CHECK(i + 1 == n); return; }
  }
  fail(__LINE__);
}

static int vector(int fd, int writing, unsigned char *buf, int n) {
  int split = writing ? 61 : 17;
  if (split > n) split = n;
  u32 vec[4] = {PTR(buf), split, PTR(buf + split), n - split};
  return call(writing ? 146 : 145, fd, PTR(vec), 2);
}

static void handoff(int host) {
  int p[2], n = -1, status = -1;
  volatile int local = 17;
  marker = 29;
  if (!host) CHECK(!call(12, PTR("/ram"), 0, 0));
  call(60, 0077, 0, 0);
  CHECK(!call(331, PTR(p), NONBLOCK, 0));
  int pid = call(2, 0, 0, 0);
  CHECK(pid >= 0);
  if (!pid) {
    CHECK(READ(p[0], data, 1) == -11 && vector(p[0], 0, data, 24) == -11);
    CHECK(WRITE(p[1], data, 4096) == 4096);
    if (!host) {
      CHECK(WRITE(p[1], data, 1) == -11 && vector(p[1], 1, data, 77) == -11);
      CHECK(READ(p[0], data, 1) == 1);
    }
    local = 19;
    marker = 31;
    CHECK(call(60, 0002, 0, 0) == 0077);
    CHECK(!call(12, PTR(host ? "/" : "/dev"), 0, 0));
    CHECK(!YIELD());
    CHECK(local == 19 && marker == 31 && call(60, 0022, 0, 0) == 0002);
    cwd(host ? "/" : "/dev");
    if (!host) CHECK(!call(54, p[0], FIONREAD, PTR(&n)) && n == 4094);
    finish(23);
  }
  if (!host) {
    // An accidental switch on any nonblocking call leaves 0 or 4096 bytes.
    CHECK(!call(54, p[0], FIONREAD, PTR(&n)) && n == 4095);
    CHECK(!call(7, pid, PTR(&status), 1) && status == -1);
    CHECK(READ(p[0], data, 1) == 1);
    cwd("/ram");
  }
  CHECK(local == 17 && marker == 29 && call(60, 0027, 0, 0) == 0077);
  local = 37;
  marker = 41;
  reap(pid, 23);
  CHECK(local == 37 && marker == 41 && call(60, 0022, 0, 0) == 0027);
  if (!host) cwd("/ram");
  CHECK(!CLOSE(p[0]) && !CLOSE(p[1]));
}

static unsigned char sample(int i) {
  return (unsigned char)(29 * i + (i >> 8) + 7);
}

// In each direction the first vector exceeds the ring. The child retries
// with another vector and the parent uses scalar I/O. Distinct buffers and
// iovec boundaries catch reuse of the other task's vector scratch area.
static void stream(int host, int child_writes) {
  int p[2];
  CHECK(!call(42, PTR(p), 0, 0));
  int pid = call(2, 0, 0, 0);
  CHECK(pid >= 0);
  int writing = pid ? !child_writes : child_writes;
  int fd = p[writing];
  if (!host && pid && !child_writes) {
    // Child is blocked reading. A second empty read cannot make progress.
    CHECK(READ(p[0], data, 1) == -11);
  }
  CHECK(!CLOSE(p[!writing]));
  unsigned char *buf = data + writing;
  for (int i = 0; i < COUNT; ++i) buf[i] = writing ? sample(i) : 0;
  int done = 0;
  while (done < COUNT) {
    int left = COUNT - done;
    int n;
    if (!done || !pid) n = vector(fd, writing, buf + done, left);
    else if (writing) n = WRITE(fd, buf + done, left);
    else n = READ(fd, buf + done, left);
    CHECK(n > 0 && n <= left);
    done += n;
  }
  if (!writing) {
    for (int i = 0; i < COUNT; ++i) CHECK(buf[i] == sample(i));
    CHECK(!READ(fd, data, 1));
  }
  CHECK(!CLOSE(fd));
  if (!pid) finish(32 + child_writes);
  reap(pid, 32 + child_writes);
}

static int wait4(int pid, int *status, unsigned options) {
  int nr = 114;
  __asm__ volatile("int $0x80" : "+a"(nr) : "b"(pid), "c"(status), "d"(options), "S"(0)
                   : "cc", "memory");
  return nr;
}

// No signal delivery in XilianOS. A writer stalled on a full pipe must
// wake on last reader close even when the ring still has no room.
static void broken(void) {
  int p[2], status = -1;
  CHECK(!call(331, PTR(p), 0x80000, 0));
  int pid = call(2, 0, 0, 0);
  CHECK(pid >= 0);
  if (!pid) {
    CHECK(!CLOSE(p[0]) && WRITE(p[1], data, 4096) == 4096);
    CHECK(WRITE(p[1], data, 1) == -32);
    CHECK(!YIELD()); // The only other task is waiting for this exit.
    finish(43);
  }
  CHECK(!wait4(pid, &status, 1) && status == -1);
  CHECK(wait4(pid, &status, 0) == -11 && status == -1);
  CHECK(call(11, PTR("/ram/missing"), 0, 0) == -2);
  CHECK(call(55, p[0], 1, 0) == 1 && !CLOSE(p[0]));
  CHECK(wait4(pid, &status, 0) == pid && status == (43 << 8));
  CHECK(!CLOSE(p[1]));
}

// An oversized live heap can be shrunk to retry a failed switch.
static void oversized(void) {
  int pid = call(2, 0, 0, 0);
  CHECK(pid >= 0);
  if (!pid) {
    CHECK(!YIELD());
    finish(46);
  }
  int base = call(45, 0, 0, 0);
  CHECK(base > 0 && base < 0x220000);
  CHECK(call(45, 0x220000, 0, 0) == 0x220000);
  CHECK(YIELD() == -12 && wait4(pid, 0, 0) == -12);
  CHECK(!wait4(pid, 0, 1) && call(45, base, 0, 0) == base);
  reap(pid, 46);
}

static volatile u32 first = 0x13579bdf, second = 0x2468ace0, third = 0xa5a55a5a;
static u32 gs_word(void) {
  u32 word;
  __asm__ volatile("movl %%gs:0,%0" : "=a"(word) :: "memory");
  return word;
}

static void tls(void) {
  u32 desc[4] = {(u32)-1, PTR(&first), 0xfffff, 0x51};
  CHECK(!call(243, PTR(desc), 0, 0) && desc[0] == 6);
  __asm__ volatile("movw %0,%%gs" :: "r"((unsigned short)0x33) : "memory");
  CHECK(gs_word() == first);
  int pid = call(2, 0, 0, 0);
  CHECK(pid >= 0 && gs_word() == first);
  if (!pid) {
    desc[1] = PTR(&second);
    CHECK(!call(243, PTR(desc), 0, 0) && gs_word() == second);
    CHECK(!YIELD() && gs_word() == second);
    second = 0xface1234;
    CHECK(!YIELD() && gs_word() == 0xface1234);
    finish(47);
  }
  desc[1] = PTR(&third);
  CHECK(!call(243, PTR(desc), 0, 0) && gs_word() == third);
  CHECK(!YIELD() && gs_word() == third);
  reap(pid, 47);
  CHECK(gs_word() == third && second == 0x2468ace0);
}

int tool_main(int argc, char **argv) {
  if (argc == 2 && option(argv[1], 'f')) {
    for (unsigned i = 0; i < sizeof data; ++i) data[i] = "red-red\n"[i % 8];
    int fd = call(5, PTR("/ram/rows"), 0xc1, 0600); // O_WRONLY | O_CREAT | O_EXCL
    CHECK(fd >= 0 && WRITE(fd, data, sizeof data) == (int)sizeof data && !CLOSE(fd));
    out("i386 rows ready\n");
    return 0;
  }
  int rc = YIELD();
  if (rc == -38) {
    out("i386 coop ENOSYS\n");
    return 77;
  }
  CHECK(!rc);
  if (argc == 2 && option(argv[1], 't')) {
    tls();
    out("i386 coop TLS OK\n");
    return 0;
  }
  if (argc == 2 && option(argv[1], 'e')) {
    broken();
    oversized();
    out("i386 coop retry OK\n");
    return 0;
  }
  int host = argc == 2 && option(argv[1], 'h');
  CHECK(host || argc == 1);
  handoff(host);
  stream(host, 1);
  stream(host, 0);
  out("i386 coop OK\n");
  return 0;
}
