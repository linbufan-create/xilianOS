// SPDX-License-Identifier: GPL-3.0-only
// PC only. The active guest owns the three i386 TLS slots.
// Like ordinary pointers in this flat kernel, TLS bases are not isolated.
#include "linux_tls.h"
#include "linux_memory.h"
#include <string.h>

enum { TLS_FIRST = 6, TLS_COUNT = 3 };
struct descriptor {
  uint16_t limit_lo, base_lo;
  uint8_t base_mid, access, granularity, base_hi;
};
_Static_assert(sizeof(struct descriptor) == 8, "GDT descriptor");
extern volatile struct descriptor pc_tls_slots[TLS_COUNT]; // start.asm
static struct descriptor parent_slots[TLS_COUNT];
static uint16_t parent_fs, parent_gs;

// The low seven bits of the i386 user_desc flags word are significant.
struct user_desc {
  uint32_t entry, base, limit, flags;
};
enum {
  SEG32 = 1, DOWN = 2, CODE = 4, READONLY = 8, PAGES = 16, ABSENT = 32, USABLE = 64
};

// Rewriting the GDT does not invalidate a cached segment base. Reload only
// matching selectors, using the null selector when deleting a live slot.
static void refresh(uint32_t entry, int clear) {
  uint16_t fs, gs;
  __asm__ volatile("movw %%fs,%0; movw %%gs,%1" : "=r"(fs), "=r"(gs));
  if ((fs & ~3u) == entry * 8)
    __asm__ volatile("movw %0,%%fs" :: "r"((uint16_t)(clear ? 0 : fs)) : "memory");
  if ((gs & ~3u) == entry * 8)
    __asm__ volatile("movw %0,%%gs" :: "r"((uint16_t)(clear ? 0 : gs)) : "memory");
}

int linux_set_thread_area(uint32_t heap, uint32_t addr) {
  struct user_desc arg;
  if (!linux_buffer_valid(heap, addr, sizeof arg)) return -14;
  memcpy(&arg, (const void *)addr, sizeof arg);
  unsigned flags = arg.flags & 0x7f;
  int clear = !arg.base && !arg.limit && (!flags || flags == (READONLY | ABSENT));
  if (!clear && (flags & (SEG32 | CODE | ABSENT)) != SEG32) return -22;

  unsigned slot = arg.entry - TLS_FIRST;
  if (arg.entry == 0xffffffffu) {
    for (slot = 0; slot < TLS_COUNT && pc_tls_slots[slot].access; ++slot) {}
    if (slot == TLS_COUNT) return -3; // ESRCH
    arg.entry = TLS_FIRST + slot;
    memcpy((void *)addr, &arg.entry, sizeof arg.entry);
  } else if (slot >= TLS_COUNT) return -22;

  struct descriptor d = {0};
  if (!clear) {
    d.base_lo = arg.base;
    d.base_mid = arg.base >> 16;
    d.base_hi = arg.base >> 24;
    d.limit_lo = arg.limit;
    // Present, DPL 3, data, accessed. Never accept caller-supplied GDT bits.
    d.access = 0xf1 | (flags & DOWN ? 4 : 0) | (flags & READONLY ? 0 : 2);
    d.granularity = 0x40 | ((arg.limit >> 16) & 15) |
                    (flags & PAGES ? 0x80 : 0) | (flags & USABLE ? 0x10 : 0);
  }
  pc_tls_slots[slot] = d;
  refresh(arg.entry, clear);
  return 0;
}

int linux_get_thread_area(uint32_t heap, uint32_t addr) {
  struct user_desc arg;
  if (!linux_buffer_valid(heap, addr, sizeof arg.entry)) return -14;
  memcpy(&arg.entry, (const void *)addr, sizeof arg.entry);
  unsigned slot = arg.entry - TLS_FIRST;
  if (slot >= TLS_COUNT) return -22;
  if (!linux_buffer_valid(heap, addr, sizeof arg)) return -14;

  struct descriptor d = pc_tls_slots[slot];
  arg.base = d.base_lo | (d.base_mid << 16) | ((uint32_t)d.base_hi << 24);
  arg.limit = d.limit_lo | ((d.granularity & 15) << 16);
  arg.flags = (d.granularity & 0x40 ? SEG32 : 0) | (d.access & 4 ? DOWN : 0) |
              (d.access & 2 ? 0 : READONLY) | (d.granularity & 0x80 ? PAGES : 0) |
              (d.access & 0x80 ? 0 : ABSENT) | (d.granularity & 0x10 ? USABLE : 0);
  memcpy((void *)addr, &arg, sizeof arg);
  return 0;
}

void linux_tls_reset(void) {
  // Match the flat data selector installed by start.asm before dropping TLS.
  __asm__ volatile("movw %0,%%fs; movw %0,%%gs" :: "r"((uint16_t)0x10) : "memory");
  for (unsigned i = 0; i < TLS_COUNT; ++i) pc_tls_slots[i] = (struct descriptor){0};
}

void linux_tls_fork(void) {
  __asm__ volatile("movw %%fs,%0; movw %%gs,%1" : "=r"(parent_fs), "=r"(parent_gs));
  for (unsigned i = 0; i < TLS_COUNT; ++i) parent_slots[i] = pc_tls_slots[i];
}

void linux_tls_resume(void) {
  // Restore GDT entries before reloading the hidden segment bases, even
  // when the child left the same selectors loaded with different bases.
  for (unsigned i = 0; i < TLS_COUNT; ++i) pc_tls_slots[i] = parent_slots[i];
  __asm__ volatile("movw %0,%%fs; movw %1,%%gs" :: "r"(parent_fs), "r"(parent_gs) : "memory");
}

void linux_tls_switch(void) {
  struct descriptor slots[TLS_COUNT];
  uint16_t fs, gs;
  __asm__ volatile("movw %%fs,%0; movw %%gs,%1" : "=r"(fs), "=r"(gs));
  for (unsigned i = 0; i < TLS_COUNT; ++i) slots[i] = pc_tls_slots[i];
  linux_tls_resume();
  for (unsigned i = 0; i < TLS_COUNT; ++i) parent_slots[i] = slots[i];
  parent_fs = fs;
  parent_gs = gs;
}
