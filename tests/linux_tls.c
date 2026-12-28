// SPDX-License-Identifier: GPL-3.0-only
// Run this exact ELF on Linux i386 and twice via linux :uart on the PC kernel.
#include "tools/tool.h"

struct descriptor { u32 entry, base, limit, flags; };
struct tcb { u32 self, value; };
#define CHECK(x) do { if (!(x)) return __LINE__; } while (0)

static int set(struct descriptor *d) { return call(243, PTR(d), 0, 0); }
static int get(struct descriptor *d) { return call(244, PTR(d), 0, 0); }
static u32 gs_self(void) {
  u32 self;
  __asm__ volatile("movl %%gs:0,%0" : "=r"(self) :: "memory");
  return self;
}

int tool_main(int argc, char **argv) {
  (void)argc;
  (void)argv;
  unsigned short gs, fs;
  __asm__ volatile("movw %%gs,%0; movw %%fs,%1" : "=r"(gs), "=r"(fs));
  CHECK(!gs || gs == 0x10);
  CHECK(!fs || fs == 0x10);
  CHECK(set(0) == -14 && get(0) == -14);
  struct tcb a = {PTR(&a), 42}, b = {PTR(&b), 17};
  struct descriptor d = {1, PTR(&a), 0xfffff, 0x51};
  CHECK(set(&d) == -22 && get(&d) == -22);
  d.entry = -1;
  CHECK(get(&d) == -22);
  d.flags = 0x50; // 16-bit
  CHECK(set(&d) == -22);
  d.flags = 0x55; // code
  CHECK(set(&d) == -22);
  d.flags = 0x71; // not present
  CHECK(set(&d) == -22);

  // Like i386 libc, allocate a page-granular segment and load the user selector.
  d.flags = 0x51;
  CHECK(!set(&d));
  u32 first = d.entry;
  CHECK(first == 6 || first == 12); // native i386 or x86-64 compat
  struct descriptor readback = {first, 0, 0, 0};
  CHECK(!get(&readback) && readback.entry == first && readback.base == PTR(&a));
  CHECK(readback.limit == 0xfffff && readback.flags == 0x51);
  gs = (first << 3) | 3;
  __asm__ volatile("movw %0,%%gs" :: "r"(gs) : "memory");
  CHECK(gs_self() == PTR(&a));
  __asm__ volatile("movl $123,%%gs:4" ::: "memory");
  CHECK(a.value == 123);

  struct descriptor second = {-1, PTR(&a), sizeof a - 1, 1};
  CHECK(!set(&second) && second.entry == first + 1);
  fs = (second.entry << 3) | 3;
  __asm__ volatile("movw %0,%%fs" :: "r"(fs) : "memory");
  d.base = PTR(&b);
  CHECK(!set(&d) && gs_self() == PTR(&b)); // no explicit reload
  u32 value;
  __asm__ volatile("movl %%fs:4,%0" : "=r"(value) :: "memory");
  CHECK(value == 123);
  d.flags = 5;
  CHECK(set(&d) == -22 && gs_self() == PTR(&b));

  struct descriptor third = {-1, 0xabcde012, 0x1234567, 0x0b};
  CHECK(!set(&third) && third.entry == first + 2);
  readback.entry = third.entry;
  CHECK(!get(&readback) && readback.base == third.base);
  CHECK(readback.limit == 0x34567 && readback.flags == 0x0b);
  second.entry = -1;
  CHECK(set(&second) == -3 && second.entry == (u32)-1);
  struct descriptor clear = {third.entry, 0, 0, 0};
  CHECK(!set(&clear) && !get(&readback));
  CHECK(!readback.base && !readback.limit && readback.flags == 0x28);
  CHECK(!set(&second) && second.entry == third.entry);

  clear.entry = first;
  clear.flags = 0x28;
  CHECK(!set(&clear));
  __asm__ volatile("movw %%gs,%0" : "=r"(gs));
  CHECK(!gs);
  d.flags = 0x51;
  d.entry = -1;
  CHECK(!set(&d) && d.entry == first);
  gs = (first << 3) | 3;
  __asm__ volatile("movw %0,%%gs" :: "r"(gs) : "memory");
  CHECK(gs_self() == PTR(&b));
  // Deliberately exit with both selectors loaded and no free TLS slots.
  out("i386 TLS GS OK\n");
  return 0;
}
