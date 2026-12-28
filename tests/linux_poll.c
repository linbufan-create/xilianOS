// SPDX-License-Identifier: GPL-3.0-only
// Linux i386 poll and _newselect. -h runs the common Linux reference cases.
// -e checks descriptor and pointer boundaries, -t checks i386 timeout layouts.
#include "tools/tool.h"

enum { IN = 1, OUT = 4, ERR = 8, HUP = 16, NVAL = 32 };
struct event { int fd; short events, revents; };
struct timeout { int sec, usec; };
_Static_assert(sizeof(struct event) == 8 && sizeof(struct timeout) == 8, "i386 layouts");
#define CHECK(x) do { if (!(x)) fail(__LINE__); } while (0)
#define POLL(p,n,t) call(168,PTR(p),n,t)
#define CLOSE(fd) call(6,fd,0,0)
// A variable shift ORed into another word can compile to BTS on i386.
// Keep the same test runnable on older compact bitstreams.
#ifdef XOS_POLL_REG_BITOPS
#define BIT(fd) (1u << (fd))
#else
static __attribute__((noinline)) u32 bit(unsigned fd) { return 1u << fd; }
#define BIT(fd) bit(fd)
#endif
static struct timeout zero;

static _Noreturn void finish(int code) {
  call(1, code, 0, 0);
  __builtin_unreachable();
}

static void fail(unsigned line) {
  out("poll check ");
  number(line);
  out("\n");
  finish(1);
}

static int select32(int nfds, void *r, void *w, void *x, void *timeout) {
  int nr = 142;
  __asm__ volatile("int $0x80" : "+a"(nr)
                   : "b"(nfds), "c"(r), "d"(w), "S"(x), "D"(timeout)
                   : "memory", "cc");
  return nr;
}

static void event(struct event *p, int fd, short mask) {
  p->fd = fd;
  p->events = mask;
  p->revents = -1;
}

static void readiness(void) {
  int p[2];
  char c;
  CHECK(!call(42, PTR(p), 0, 0));
  int r = p[0], w = p[1];
  CHECK(r >= 3 && w > r && w < 31);
  struct event ev[6];
  event(ev, r, IN | OUT);
  event(ev+1, w, IN | OUT);
  event(ev+2, -1, IN | OUT);
  event(ev+3, r, IN);
  event(ev+4, r, 0);
  event(ev+5, 1, OUT);
  CHECK(POLL(ev, 6, 0) == 2);
  CHECK(!ev[0].revents && ev[1].revents == OUT && !ev[2].revents);
  CHECK(!ev[3].revents && !ev[4].revents && ev[5].revents == OUT);
  CHECK(ev[2].fd == -1 && ev[2].events == (IN | OUT));
  u32 rd = BIT(r), wr = BIT(w), ex = rd | wr;
  CHECK(select32(w+1, &rd, &wr, &ex, &zero) == 1 && !rd && wr == BIT(w) && !ex);

  CHECK(call(4, w, PTR("P"), 1) == 1 && POLL(ev, 6, 0) == 4);
  CHECK(ev[0].revents == IN && ev[3].revents == IN && !ev[4].revents);
  CHECK(call(63, r, 31, 0) == 31);
  rd = BIT(r) | BIT(31);
  wr = BIT(w);
  ex = rd | wr;
  CHECK(select32(32, &rd, &wr, &ex, &zero) == 3);
  CHECK(rd == (BIT(r) | BIT(31)) && wr == BIT(w) && !ex);
  CHECK(!CLOSE(31));
  rd = BIT(31);
  CHECK(select32(32, &rd, 0, 0, &zero) == -9);
  rd = BIT(r) | BIT(31);
  CHECK(select32(31, &rd, 0, 0, &zero) == 1 && rd == BIT(r));
  event(ev+2, 31, 0);
  CHECK(POLL(ev, 6, 0) == 5 && ev[2].revents == NVAL);

  // HUP and ERR are reported even if events is zero. A drained reader
  // gets HUP alone from poll, but remains readable as EOF in select.
  CHECK(!CLOSE(w) && POLL(ev, 5, 0) == 5);
  CHECK(ev[0].revents == (IN | HUP) && ev[1].revents == NVAL);
  CHECK(ev[3].revents == (IN | HUP) && ev[4].revents == HUP);
  CHECK(call(3, r, PTR(&c), 1) == 1 && c == 'P');
  CHECK(POLL(ev, 1, 0) == 1 && ev[0].revents == HUP);
  rd = wr = ex = BIT(r);
  CHECK(select32(r+1, &rd, &wr, &ex, &zero) == 1 && rd == BIT(r) && !wr && !ex);
  CHECK(!call(3, r, PTR(&c), 1) && !CLOSE(r));

  CHECK(!call(42, PTR(p), 0, 0) && !CLOSE(p[0]));
  w = p[1];
  event(ev, w, OUT);
  event(ev+1, w, 0);
  CHECK(POLL(ev, 2, 0) == 2 && ev[0].revents == (OUT | ERR) && ev[1].revents == ERR);
  rd = wr = ex = BIT(w);
  CHECK(select32(w+1, &rd, &wr, &ex, &zero) == 2);
  CHECK(rd == BIT(w) && wr == BIT(w) && !ex && !CLOSE(w));
}

static void blocking(int host, int use_select) {
  int p[2], status = -1;
  CHECK(!call(42, PTR(p), 0, 0));
  int r = p[0], w = p[1];
  struct event ev;
  event(&ev, r, IN);
  u32 rd = BIT(r), ex = BIT(r);
  int pid = call(2, 0, 0, 0);
  CHECK(pid >= 0);
  if (!pid) {
    CHECK(!CLOSE(w));
    if (use_select) {
      CHECK(select32(r+1, &rd, 0, &ex, 0) == 1 && rd == BIT(r) && !ex);
    } else {
      CHECK(POLL(&ev, 1, -1) == 1 && ev.fd == r && ev.events == IN && ev.revents == IN);
    }
    char c;
    CHECK(call(3, r, PTR(&c), 1) == 1 && c == 'x');
    CHECK(!CLOSE(r));
    finish(51 + use_select);
  }
  CHECK(!call(7, pid, PTR(&status), 1) && status == -1);
  if (!host) {
    // Both readers need the same writer. No byte or child exit is ready.
    if (use_select) CHECK(POLL(&ev, 1, -1) == -11);
    else CHECK(select32(r+1, &rd, 0, 0, 0) == -11);
  }
  CHECK(!CLOSE(r) && call(4, w, PTR("x"), 1) == 1);
  CHECK(call(7, pid, PTR(&status), 0) == pid && status == ((51 + use_select) << 8));
  CHECK(!CLOSE(w));
}

// A peer that closes one alias must not wake a waiter until the last
// reference goes away. Request no bits so only ERR or HUP can wake us.
static void last_close(int host, int writer) {
  static unsigned char block[4096];
  int p[2], status = -1;
  CHECK(!call(42, PTR(p), 0, 0));
  if (writer) CHECK(call(4, p[1], PTR(block), sizeof block) == (int)sizeof block);
  int fd = p[writer], other = p[!writer];
  int pid = call(2, 0, 0, 0);
  CHECK(pid >= 0);
  if (!pid) {
    struct event ev;
    CHECK(!CLOSE(other));
    event(&ev, fd, 0);
    CHECK(POLL(&ev, 1, -1) == 1 && ev.revents == (writer ? ERR : HUP));
    CHECK(!CLOSE(fd));
    finish(53 + writer);
  }
  int alias = call(41, other, 0, 0);
  CHECK(alias >= 0 && !CLOSE(fd) && !CLOSE(other));
  CHECK(!call(158, 0, 0, 0));
  CHECK(!call(7, pid, PTR(&status), 1) && status == -1);
  if (!host) CHECK(call(7, pid, PTR(&status), 0) == -11 && status == -1);
  CHECK(!CLOSE(alias));
  CHECK(call(7, pid, PTR(&status), 0) == pid && status == ((53 + writer) << 8));
}

static void edges(void) {
  struct event ev[33];
  for (int i = 0; i < 33; ++i) event(ev+i, 1, OUT);
  CHECK(POLL(ev, 32, 0) == 32);
  for (int i = 0; i < 32; ++i) CHECK(ev[i].revents == OUT);
  CHECK(ev[32].revents == -1 && POLL(ev, 33, 0) == -22);
  CHECK(POLL(ev, -1, 0) == -22 && POLL(1, 1, 0) == -14);
  CHECK(POLL(0x7efffcu, 1, 0) == -14 && !POLL(1, 0, 0));
  CHECK(select32(-1, 0, 0, 0, &zero) == -22);
  CHECK(select32(33, 0, 0, 0, &zero) == -22);
  CHECK(select32(1, (void *)1, 0, 0, &zero) == -14);
  CHECK(select32(1, 0, (void *)1, 0, &zero) == -14);
  CHECK(select32(1, 0, 0, (void *)1, &zero) == -14);
  CHECK(select32(0, 0, 0, 0, (void *)1) == -14);
  CHECK(select32(32, (void *)0x7efffe, 0, 0, &zero) == -14);
  struct timeout t = {-1, 0};
  CHECK(select32(0, 0, 0, 0, &t) == -22);
  t.sec = 0;
  t.usec = -1;
  CHECK(select32(0, 0, 0, 0, &t) == -22);

  // Both record types may be unaligned. Observe guard bytes on each side.
  struct __attribute__((packed)) {
    unsigned char left;
    u32 word;
    short events, revents;
    unsigned char right;
  } u __attribute__((aligned(4)));
  u.left = 0xa5;
  u.right = 0x5a;
  u.word = 1;
  u.events = OUT;
  u.revents = -1;
  unsigned char *odd = (unsigned char *)&u + 1;
  CHECK(POLL(odd, 1, 1) == 1 && u.word == 1 && u.events == OUT && u.revents == OUT);
  CHECK(u.left == 0xa5 && u.right == 0x5a);
  u.word = BIT(1);
  t.usec = 1000;
  CHECK(select32(2, 0, odd, 0, &t) == 1 && u.word == BIT(1));
  CHECK(u.left == 0xa5 && u.right == 0x5a && u.events == OUT && u.revents == OUT);

  int p[2];
  CHECK(!call(42, PTR(p), 0, 0));
  event(ev, p[0], IN);
  CHECK(POLL(ev, 1, 1) == -95 && POLL(ev, 1, -1) == -11);
  u32 rd = BIT(p[0]);
  t.sec = 0;
  t.usec = 1000;
  CHECK(select32(p[0]+1, &rd, 0, 0, &t) == -95);
  rd = BIT(p[0]);
  CHECK(select32(p[0]+1, &rd, 0, 0, 0) == -11);
  CHECK(!CLOSE(p[0]) && !CLOSE(p[1]));
}

static int pselect6(int nr, int nfds, u32 *rd, u32 *wr, int *ts, u32 *sigarg) {
  // The sixth argument uses EBP. Push its value before changing ESP so a
  // stack-relative memory operand addresses the original argument slot.
  __asm__ volatile("pushl %[sig]\n pushl %%ebp\n movl 4(%%esp), %%ebp\n"
                   "int $0x80\n popl %%ebp\n addl $4, %%esp"
                   : "+a"(nr)
                   : "b"(nfds), "c"(rd), "d"(wr), "S"(0), "D"(ts), [sig] "m"(sigarg)
                   : "memory", "cc");
  return nr;
}

static int ppoll(int nr, struct event *ev, int *ts, u32 *mask) {
  __asm__ volatile("int $0x80" : "+a"(nr)
                   : "b"(ev), "c"(1), "d"(ts), "S"(mask), "D"(8)
                   : "memory", "cc");
  return nr;
}

static void time_calls(int host) {
  int p[2];
  CHECK(!call(42, PTR(p), 0, 0));
  int r = p[0], w = p[1];
  u32 rd = BIT(r), wr = BIT(w), ex = rd | wr;
  u32 args[5] = {w+1, PTR(&rd), PTR(&wr), PTR(&ex), PTR(&zero)};
  CHECK(call(82, PTR(args), 0, 0) == 1 && !rd && wr == BIT(w) && !ex);
  CHECK(call(82, 1, 0, 0) == -14);
  u32 sigarg[2] = {0, 8}, mask[2] = {1, 0};
  struct event ev;
  for (int wide = 0; wide <= 1; ++wide) {
    int sel = wide ? 413 : 308, poll = wide ? 414 : 309;
    // timespec32 has two signed words. time64 has two little-endian pairs.
    int ts[4] = {0, 0, 0, 0};
    int ns = wide ? 2 : 1;
    rd = BIT(r);
    // i386 ignores the high padding word of tv_nsec. Linux may copy
    // the remaining interval back, so set the padding before both calls.
    if (wide) ts[3] = 1;
    CHECK(!pselect6(sel, r+1, &rd, 0, ts, 0) && !rd);
    if (wide) ts[3] = 1;
    event(&ev, r, IN);
    CHECK(!ppoll(poll, &ev, ts, 0) && !ev.revents);
    ts[ns] = 999999999;
    wr = BIT(w);
    CHECK(pselect6(sel, w+1, 0, &wr, ts, sigarg) == 1 && wr == BIT(w));
    event(&ev, w, OUT);
    ts[ns] = 999999999;
    CHECK(ppoll(poll, &ev, ts, 0) == 1 && ev.revents == OUT);
    ts[ns] = 1000000000;
    CHECK(pselect6(sel, w+1, 0, &wr, ts, 0) == -22);
    CHECK(ppoll(poll, &ev, ts, 0) == -22);
    ts[ns] = 0;
    ts[ns-1] = -1;
    CHECK(pselect6(sel, w+1, 0, &wr, ts, 0) == -22);
    CHECK(ppoll(poll, &ev, ts, 0) == -22);
    if (host) continue;
    ts[ns-1] = 0;
    ts[ns] = 1;
    rd = BIT(r);
    event(&ev, r, IN);
    CHECK(pselect6(sel, r+1, &rd, 0, ts, sigarg) == -95);
    CHECK(ppoll(poll, &ev, ts, 0) == -95);
    ts[ns] = 0;
    sigarg[0] = PTR(mask);
    wr = BIT(w);
    event(&ev, w, OUT);
    CHECK(pselect6(sel, w+1, 0, &wr, ts, sigarg) == -95);
    CHECK(ppoll(poll, &ev, ts, mask) == -95);
    sigarg[0] = 0;
  }
  CHECK(!CLOSE(r) && !CLOSE(w));
}

int tool_main(int argc, char **argv) {
  int rc = POLL(0, 0, 0);
  if (rc == -38) {
    out("i386 poll ENOSYS\n");
    return 77;
  }
  CHECK(!rc);
  if (argc == 2 && option(argv[1], 'e')) {
    edges();
    out("i386 poll errors OK\n");
    return 0;
  }
  if (argc == 2 && option(argv[1], 't')) {
    time_calls(0);
    out("i386 poll time OK\n");
    return 0;
  }
  int host = argc == 2 && option(argv[1], 'h');
  CHECK(host || argc == 1);
  readiness();
  if (host) time_calls(1);
  blocking(host, 0);
  blocking(host, 1);
  last_close(host, 0);
  last_close(host, 1);
  out("i386 poll OK\n");
  return 0;
}
