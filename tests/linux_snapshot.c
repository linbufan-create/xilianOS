// SPDX-License-Identifier: GPL-3.0-only
// Exercise the fork/exec/exit memory lifecycle against host-backed SDRAM.
#include "../kernel/linux_memory.h"
#include <assert.h>
#include <stdio.h>
#include <string.h>

#define PAGE LINUX_PAGE_SIZE
#define LO LINUX_SAVE_BASE
#define HI LINUX_SAVE_END
#define STACK_SIZE (LINUX_STACK_TOP - APP_LIMIT)
#define MAX_HEAP (APP_BASE + (HI - LO) - PAGE - STACK_SIZE)

static uint8_t *const ram = (uint8_t *)test_words;
static uint8_t before[sizeof test_words];

static int map(unsigned heap, unsigned hint, unsigned size) {
  return linux_mmap2(heap, hint, size, 3, 0x22, -1, 0);
}

static void seed(void) {
  // A different pattern at each word catches swapped or repeated pages.
  for (unsigned i = 0; i < sizeof test_words / sizeof *test_words; ++i)
    test_words[i] = (i * 0x9e3779b9u) ^ 0xa53cf017u;
  memcpy(before, ram, sizeof before);
}

static void unchanged(unsigned start, unsigned size) {
  unsigned off = start - APP_BASE;
  assert(!memcmp(ram + off, before + off, size));
}

// Probe the full ledger through public operations. A hole can grow,
// a mapping is readable and a reserved page permits neither.
static int state(unsigned addr) {
  return 2 * linux_can_grow(addr, addr + PAGE) + linux_buffer_valid(APP_BASE, addr, PAGE);
}

static void reject(unsigned heap) {
  uint8_t old[(APP_LIMIT - APP_BASE) / PAGE];
  for (unsigned i = 0; i < sizeof old; ++i) old[i] = state(APP_BASE + i * PAGE);
  seed();
  assert(linux_maps_fork(heap) == -12);
  unchanged(APP_BASE, sizeof before);
  for (unsigned i = 0; i < sizeof old; ++i) assert(state(APP_BASE + i * PAGE) == old[i]);
}

static void save(unsigned heap) {
  seed();
  assert(!linux_maps_fork(heap));
  unchanged(APP_BASE, LO - APP_BASE);
  unchanged(HI, LINUX_STACK_TOP - HI);
}

static void overwrite_child(void) {
  memset(ram, 0x5c, LO - APP_BASE);
  memset(ram + HI - APP_BASE, 0xa7, LINUX_STACK_TOP - HI);
}

// Both adjacent pages are mapped. Rejected unmaps must preserve them too.
static void reserved(unsigned heap) {
  assert(linux_munmap(heap, LO, HI - LO) == -22);
  assert(linux_munmap(heap, LO - PAGE, PAGE + 1) == -22);
  assert(linux_munmap(heap, HI - PAGE, PAGE + 1) == -22);
  assert(linux_munmap(heap, LO - PAGE, HI - LO + 2 * PAGE) == -22);
  assert(linux_buffer_valid(heap, LO - PAGE, PAGE));
  assert(linux_buffer_valid(heap, HI, PAGE));
  assert(!linux_buffer_valid(heap, LO - 1, 2));
  assert(!linux_buffer_valid(heap, HI - 1, 2));
  for (unsigned addr = LO; addr < HI; addr += PAGE) assert(state(addr) == 0);
  assert(!linux_munmap(heap, LO - PAGE, PAGE));
  assert(!linux_munmap(heap, HI, PAGE));
  assert(linux_can_grow(heap, LO));
  assert(!linux_can_grow(heap, LO + 1));
  // The hint is advisory. Fill every free page outside the reservation.
  unsigned bottom = (heap + PAGE - 1) & ~(PAGE - 1);
  assert(map(heap, LO, APP_LIMIT - HI) == HI);
  assert(map(heap, bottom, LO - bottom) == (int)bottom);
  assert(map(heap, HI - PAGE, PAGE) == -12);
}

static void sparse(void) {
  const unsigned heap = APP_BASE + 2 * PAGE + 13;
  const unsigned last = APP_LIMIT - PAGE;
  linux_maps_begin();
  assert(map(heap, LO - PAGE, 1) == LO - PAGE);
  assert(map(heap, HI, PAGE) == HI);
  assert(map(heap, last, PAGE) == (int)last);
  save(heap);
  assert(linux_buffer_valid(heap, last, PAGE));
  assert(!linux_munmap(heap, last, PAGE));
  reserved(heap);

  // execve discards inherited mappings and reinstates the reservation.
  const unsigned child_heap = APP_BASE + 1;
  linux_maps_begin();
  linux_maps_reserve();
  assert(!linux_buffer_valid(child_heap, last, 1));
  assert(map(child_heap, LO - PAGE, PAGE) == LO - PAGE);
  assert(map(child_heap, HI, PAGE) == HI);
  reserved(child_heap);
  overwrite_child();
  linux_maps_resume(heap);
  unchanged(APP_BASE, heap - APP_BASE);
  unchanged(LO - PAGE, PAGE);
  unchanged(HI, PAGE);
  unchanged(last, PAGE + STACK_SIZE);
  assert(linux_buffer_valid(heap, heap - 1, 1));
  assert(!linux_buffer_valid(heap, heap - 1, 2));
  assert(linux_buffer_valid(heap, LO - PAGE, PAGE));
  assert(linux_buffer_valid(heap, HI, PAGE));
  assert(linux_buffer_valid(heap, last, PAGE + STACK_SIZE));
  assert(!linux_buffer_valid(heap, LO - 2 * PAGE, 1));
  assert(!linux_buffer_valid(heap, HI + PAGE, 1));
  assert(ram[LO - 2 * PAGE - APP_BASE] == 0x5c);
  assert(ram[HI + PAGE - APP_BASE] == 0xa7);
  assert(map(heap, LO, HI - LO) == LO);
}

static void bounds(void) {
  const unsigned heap = APP_BASE + PAGE;
  linux_maps_begin();
  reject(APP_BASE - 1);
  reject(0);
  reject(LO + 1);
  reject(UINT32_MAX);
  assert(map(heap, LO, 1) == LO);
  reject(heap);
  assert(!linux_munmap(heap, LO, PAGE));
  assert(map(heap, HI - PAGE, 1) == HI - PAGE);
  reject(heap);
  assert(!linux_munmap(heap, HI - PAGE, PAGE));

  // One ledger page plus the stack leaves exactly MAX_HEAP - APP_BASE.
  reject(MAX_HEAP + 1);
  assert(map(MAX_HEAP, HI, 1) == HI);
  reject(MAX_HEAP);
  save(MAX_HEAP - PAGE);
  overwrite_child();
  linux_maps_resume(MAX_HEAP - PAGE);
  unchanged(APP_BASE, MAX_HEAP - PAGE - APP_BASE);
  unchanged(HI, PAGE);
  unchanged(APP_LIMIT, STACK_SIZE);
  assert(linux_buffer_valid(MAX_HEAP - PAGE, HI, PAGE));
  assert(!linux_munmap(MAX_HEAP, HI, PAGE));
  save(MAX_HEAP);
  overwrite_child();
  linux_maps_resume(MAX_HEAP);
  unchanged(APP_BASE, MAX_HEAP - APP_BASE);
  unchanged(APP_LIMIT, STACK_SIZE);
  assert(linux_can_grow(MAX_HEAP, APP_LIMIT));
}

int main(void) {
  sparse();
  bounds();
  puts("XILIANOS LINUX SNAPSHOT PASS");
}
