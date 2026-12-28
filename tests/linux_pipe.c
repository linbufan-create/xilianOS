// SPDX-License-Identifier: GPL-3.0-only
// Linux i386 reference and XilianOS single foreground pipe checks.
#include "tools/tool.h"

#define CHECK(x) do { if (!(x)) { out("pipe check "); number(__LINE__); out("\n"); return 1; } } while (0)
#define READ(fd,buf,n) call(3,fd,PTR(buf),n)
#define WRITE(fd,buf,n) call(4,fd,PTR(buf),n)
#define CLOSE(fd) call(6,fd,0,0)
#define FC(fd,op,arg) call(55,fd,op,arg)
#define NONBLOCK 0x800
#define CLOEXEC 0x80000

static unsigned char page[4097];
static u32 statbuf[24];

int tool_main(int argc, char **argv) {
  int host = argc == 2 && option(argv[1], 'h');
  CHECK(host || argc == 1);
  int p[2] = {-9, -8}, n;
  int rc = call(331, PTR(p), 1, 0);
  if (rc == -38) {
    out("i386 pipe ENOSYS\n");
    return 77;
  }
  CHECK(rc == -22 && p[0] == -9 && p[1] == -8);
  CHECK(call(331, 1, NONBLOCK, 0) == -14);
  CHECK(!call(331, PTR(p), NONBLOCK | CLOEXEC, 0));
  int r = p[0], w = p[1];
  CHECK(r == 3 && w == 4);
  CHECK(FC(r, 1, 0) == 1 && FC(w, 1, 0) == 1);
  CHECK(FC(r, 3, 0) == NONBLOCK && FC(w, 3, 0) == NONBLOCK + 1);
  CHECK(FC(r, 1032, 0) >= 4096);
  CHECK(call(19, r, 0, 0) == -29 && call(19, w, 0, 0) == -29);
  CHECK(!call(197, r, PTR(statbuf), 0));
  CHECK((statbuf[4] & 0170000) == 0010000 && !statbuf[11]);
  u32 ino = statbuf[22];
  CHECK(!call(197, w, PTR(statbuf), 0) && statbuf[22] == ino);
  CHECK(READ(w, page, 1) == -9 && WRITE(r, page, 1) == -9);
  CHECK(READ(r, page, 1) == -11 && !READ(r, page, 0));
  CHECK(call(54, r, 0x541b, 1) == -14);
  if (!host) {
    u32 pipe_dev = statbuf[0];
    CHECK(!call(195, PTR("/dev/null"), PTR(statbuf), 0) && statbuf[0] != pipe_dev);
    CHECK(call(42, PTR(p), 0, 0) == -23 && p[0] == r && p[1] == w);
    CHECK(call(133, w, 0, 0) == -20 && call(220, w, PTR(page), 32) == -20);
    CHECK(call(94, r, 0600, 0) == -1);
    CHECK(call(54, r, 1, 0) == -25);
    CHECK(call(3, r, 0, 1) == -14 && call(4, w, 0, 1) == -14);
    CHECK(WRITE(w, page, 4095) == 4095);
    u32 vec[4] = {PTR("A"), 1, PTR("B"), 1};
    CHECK(call(146, w, PTR(vec), 2) == -11);
    CHECK(WRITE(w, "xy", 2) == -11);
    CHECK(WRITE(w, "z", 1) == 1 && WRITE(w, "q", 1) == -11);
    CHECK(!call(54, w, 0x541b, PTR(&n)) && n == 4096);
    CHECK(READ(r, page, 4094) == 4094);
    CHECK(WRITE(w, "ab", 2) == 2 && READ(r, page, 4) == 4);
    CHECK(!page[0] && page[1] == 'z' && page[2] == 'a' && page[3] == 'b');
    CHECK(WRITE(w, page, 4097) == 4096 && READ(r, page, 4097) == 4096);
    CHECK(page[1] == 'z' && page[3] == 'b');
    vec[0] = PTR(page);
    vec[1] = 2048;
    vec[2] = PTR(page + 2048);
    vec[3] = 2049;
    CHECK(call(146, w, PTR(vec), 2) == 4096 && READ(r, page, 4095) == 4095);
    vec[1] = 4096;
    vec[3] = 1;
    CHECK(call(146, w, PTR(vec), 2) == 4095 && READ(r, page, 4096) == 4096);
    CHECK(call(3, w, 0, 1) == -9 && call(4, r, 0, 1) == -9);
    vec[1] = 1;
    vec[2] = 1;
    CHECK(call(146, w, PTR(vec), 2) == -14);
    CHECK(!call(54, r, 0x541b, PTR(&n)) && !n);
  }
  int alias = call(41, w, 0, 0);
  CHECK(alias == 5 && FC(alias, 1, 0) == 0);
  CHECK(!FC(alias, 4, 0) && FC(w, 3, 0) == 1);
  CHECK(FC(r, 3, 0) == NONBLOCK);
  CHECK(!CLOSE(w));
  u32 iov[4] = {PTR("ab"), 2, PTR("cde"), 3};
  CHECK(call(146, alias, PTR(iov), 2) == 5);
  CHECK(!call(54, r, 0x541b, PTR(&n)) && n == 5);
  iov[0] = PTR(page + 2);
  iov[2] = PTR(page + 5);
  CHECK(call(145, r, PTR(iov), 2) == 5);
  CHECK(page[2] == 'a' && page[3] == 'b' && page[5] == 'c' && page[7] == 'e');
  CHECK(READ(r, page, 1) == -11);
  CHECK(!CLOSE(alias) && READ(r, page, 1) == 0 && !CLOSE(r));
  if (!host) {
    CHECK(!call(42, PTR(p), 0, 0) && !CLOSE(p[0]));
    CHECK(WRITE(p[1], "x", 1) == -32 && !WRITE(p[1], page, 0));
    CHECK(!CLOSE(p[1]));
    for (int i = 3; i < 31; ++i) CHECK(call(41, 1, 0, 0) == i);
    CHECK(call(42, PTR(p), 0, 0) == -24);
    CHECK(call(41, 1, 0, 0) == 31);
    for (int i = 3; i < 32; ++i) CHECK(!CLOSE(i));
  }
  CHECK(!call(42, PTR(p), 0, 0) && p[0] == 3 && p[1] == 4);
  CHECK(!FC(3, 1, 0) && !FC(4, 1, 0));
  int pid = call(2, 0, 0, 0);
  if (!pid) {
    CHECK(!CLOSE(3));
    CHECK(call(63, 4, 1, 0) == 1 && !CLOSE(4));
    CHECK(!FC(1, 4, NONBLOCK));
    CHECK(WRITE(1, "child", 5) == 5);
    return 37;
  }
  CHECK(pid > 0 && call(7, pid, PTR(&n), 0) == pid && n == (37 << 8));
  CHECK(FC(4, 3, 0) == NONBLOCK + 1 && !CLOSE(4));
  CHECK(READ(3, page, 8) == 5 && page[0] == 'c' && page[4] == 'd');
  CHECK(!READ(3, page, 1) && !CLOSE(3));
  out("i386 pipe OK\n");
  return 0;
}
