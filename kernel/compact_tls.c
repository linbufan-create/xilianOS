// SPDX-License-Identifier: GPL-3.0-only
// Optional single GS slot for trusted XL33 guests. No FS, GDT or isolation.
#include "linux_tls.h"
#include "linux_memory.h"
#include "tn20.h"
#include <string.h>

enum {
  CAP = 0xb0, BASE_LO = 0xb1, BASE_MID = 0xb2, BASE_HI = 0xb3, COMMIT = 0xb4,
  SLOT = 6, FLAGS = 0x51, EMPTY = 0x28, LIMIT = 0xfffff
};

struct user_desc { uint32_t entry, base, limit, flags; };
static uint32_t slot_base;
static int present;
static uint32_t parent_base;
static int parent_present;
static uint16_t parent_gs;

int compact_tls_available(void) {
  return tn20_in(CAP) == 0x67;
}

static void clear_slot(void) {
  // Commit zero also invalidates the active GS selector.
  tn20_out(COMMIT, 0);
  present = 0;
  slot_base = 0;
}

static void set_slot(uint32_t base) {
  tn20_out(BASE_LO, base);
  tn20_out(BASE_MID, base >> 8);
  tn20_out(BASE_HI, base >> 16);
  tn20_out(COMMIT, 1);
  slot_base = base;
  present = 1;
}

void linux_tls_reset(void) {
  if (compact_tls_available()) clear_slot();
}

void linux_tls_fork(void) {
  if (!compact_tls_available()) return;
  parent_base = slot_base;
  parent_present = present;
  __asm__ volatile("movw %%gs,%0" : "=r"(parent_gs));
}

void linux_tls_resume(void) {
  if (!compact_tls_available()) return;
  // The parent may have installed a descriptor without loading GS.
  if (!parent_present) clear_slot();
  else {
    set_slot(parent_base);
    __asm__ volatile("movw %0,%%gs" :: "r"(parent_gs) : "memory");
  }
}

void linux_tls_switch(void) {
  if (!compact_tls_available()) return;
  uint32_t base = slot_base;
  int active = present;
  uint16_t gs;
  __asm__ volatile("movw %%gs,%0" : "=r"(gs));
  linux_tls_resume();
  parent_base = base;
  parent_present = active;
  parent_gs = gs;
}

int linux_set_thread_area(uint32_t heap, uint32_t addr) {
  if (!compact_tls_available()) return -38;
  struct user_desc arg;
  if (!linux_buffer_valid(heap, addr, sizeof arg)) return -14;
  memcpy(&arg, (const void *)(uintptr_t)addr, sizeof arg);
  unsigned flags = arg.flags & 0x7f;
  int clear = !arg.base && !arg.limit && (!flags || flags == EMPTY);
  // Only musl's flat, writable 32-bit page-granular data descriptor fits.
  if (!clear && (flags != FLAGS || arg.limit != LIMIT || arg.base >= 0x800000u))
    return -22;
  if (arg.entry == 0xffffffffu) {
    if (present) return -3;
    arg.entry = SLOT;
    memcpy((void *)(uintptr_t)addr, &arg.entry, sizeof arg.entry);
  } else if (arg.entry != SLOT) return -22;

  if (clear) clear_slot();
  else set_slot(arg.base);
  return 0;
}

int linux_get_thread_area(uint32_t heap, uint32_t addr) {
  if (!compact_tls_available()) return -38;
  struct user_desc arg;
  if (!linux_buffer_valid(heap, addr, sizeof arg.entry)) return -14;
  memcpy(&arg.entry, (const void *)(uintptr_t)addr, sizeof arg.entry);
  if (arg.entry != SLOT) return -22;
  if (!linux_buffer_valid(heap, addr, sizeof arg)) return -14;
  arg.base = slot_base;
  arg.limit = present ? LIMIT : 0;
  arg.flags = present ? FLAGS : EMPTY;
  memcpy((void *)(uintptr_t)addr, &arg, sizeof arg);
  return 0;
}
