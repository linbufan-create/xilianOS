// SPDX-License-Identifier: GPL-3.0-only
// Exercise the common i386 GS subset under Linux and XilianOS. Use "compact"
// to require exactly one slot and the compact profile's descriptor limits.
#include "tools/tool.h"

struct descriptor { u32 entry, base, limit, flags; };
struct block { u32 before, self, value, pad[2], fn; };
static struct block first, other;
#define CHECK(x) do { if (!(x)) return __LINE__; } while (0)

static int set(struct descriptor *d) { return call(243, PTR(d), 0, 0); }
static int get(struct descriptor *d) { return call(244, PTR(d), 0, 0); }
static u32 selector(void) {
  u32 value;
  __asm__ volatile("movl %%gs,%0" : "=r"(value));
  return value;
}

static u32 self(void) {
  u32 value;
  __asm__ volatile("movl %%gs:0,%0" : "=a"(value) :: "memory");
  return value;
}

static u32 target(void) { return 0x98765432; }

int tool_main(int argc, char **argv) {
  const char *s = "compact";
  int compact = argc == 2;
  if (compact) {
    const char *p = argv[1];
    while (*s && *s == *p) { ++p; ++s; }
    CHECK(!*s && !*p);
  } else CHECK(argc == 1);

  // Check both register encodings, partial writes to aliases, and flags.
  u32 a = 0x12345678, b = 0x89abcdef, flag;
  __asm__ volatile("cmpl %%eax,%%eax; xchgb %%ah,%%al; sete %%cl"
                   : "+a"(a), "=c"(flag) :: "cc");
  CHECK(a == 0x12347856 && (flag & 255) == 1);
  __asm__ volatile("xchgw %%dx,%%bx" : "+d"(a), "+b"(b));
  CHECK(a == 0x1234cdef && b == 0x89ab7856);
  __asm__ volatile("xchgl %%eax,%%edx" : "+a"(a), "+d"(b));
  CHECK(a == 0x89ab7856 && b == 0x1234cdef);

  u32 initial = selector();
  CHECK(initial == 0 || (!compact && initial == 0x10));
  CHECK(set(0) == -14 && get(0) == -14);
  first.self = PTR(&first.self);
  first.fn = PTR(target);
  other.self = PTR(&other.self);
  struct descriptor d = {1, first.self, 0xfffff, 0x51};
  CHECK(set(&d) == -22 && get(&d) == -22);
  d.entry = -1;
  CHECK(!set(&d));
  CHECK(d.entry == 6 || (!compact && d.entry == 12));
  u32 slot = d.entry;
  struct descriptor q = {slot, 0, 0, 0};
  CHECK(!get(&q) && q.entry == slot && q.base == first.self);
  CHECK(q.limit == d.limit && q.flags == d.flags);

  unsigned short gs = (slot << 3) | 3;
  __asm__ volatile("movw %0,%%gs" :: "r"(gs) : "memory");
  CHECK(selector() == gs && self() == first.self);
  __asm__ volatile("movl $123,%%gs:4; movl $456,%%gs:-4" ::: "memory");
  CHECK(first.value == 123 && first.before == 456);
  u32 value, index = 1;
  __asm__ volatile("movl %%gs:-8(,%1,4),%0" : "=r"(value) : "r"(index) : "memory");
  CHECK(value == 456);
  // LEA returns an offset even with a segment override.
  __asm__ volatile("leal %%gs:12(%1),%0" : "=r"(value) : "r"(index));
  CHECK(value == 13);
  __asm__ volatile("call *%%gs:16" : "=a"(value) :: "ecx", "edx", "cc", "memory");
  CHECK(value == 0x98765432);

  if (compact) {
    struct descriptor bad = {-1, first.self, 0xfffff, 0x51};
    CHECK(set(&bad) == -3 && bad.entry == (u32)-1);
    bad.entry = slot;
    bad.base = 0x800000;
    CHECK(set(&bad) == -22);
    bad.base = other.self;
    bad.flags = 0x11;
    CHECK(set(&bad) == -22);
    bad.flags = 0x51;
    bad.limit = 0xffffe;
    CHECK(set(&bad) == -22 && self() == first.self);
  }
  d.base = other.self;
  CHECK(!set(&d) && self() == other.self && selector() == gs);
  struct descriptor clear = {slot, 0, 0, 0x28};
  CHECK(!set(&clear) && !selector());
  CHECK(!get(&q) && !q.base && !q.limit && q.flags == 0x28);
  d.entry = -1;
  CHECK(!set(&d) && d.entry == slot);
  u32 saved = 0x55550000;
  __asm__ volatile("movw %1,%%gs; movw %%gs,%0" : "+m"(saved) : "m"(gs) : "memory");
  CHECK(saved == (0x55550000u | gs) && self() == other.self);
  // Exit with GS active. Repeating the program must start with clean state.
  out("i386 GS OK\n");
  return 0;
}
