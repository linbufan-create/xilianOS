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

// A failed switch must leave the entire arena (including the other task's
// snapshot) and all ownership entries untouched. Retry in the same direction.
static void reject_switch(unsigned out, unsigned in, int child) {
  uint8_t old[(APP_LIMIT - APP_BASE) / PAGE];
  for (unsigned i = 0; i < sizeof old; ++i) old[i] = state(APP_BASE + i * PAGE);
  memcpy(before, ram, sizeof before);
  assert(linux_maps_switch(out, in, child) == -12);
  unchanged(APP_BASE, sizeof before);
  for (unsigned i = 0; i < sizeof old; ++i) assert(state(APP_BASE + i * PAGE) == old[i]);
}

static void pattern(unsigned addr, unsigned size, unsigned tag, int write) {
  unsigned index = (addr - APP_BASE) / 4;
  for (unsigned i = index; i < index + size / 4; ++i) {
    uint32_t word = i * 0x9e3779b9u ^ tag;
    if (write) test_words[i] = word;
    else assert(test_words[i] == word);
  }
}

// Each task has one private mapping and another at the same virtual address.
// Include the final partial heap page and the entire fixed stack.
static void image(unsigned heap, unsigned mapping, unsigned tag, int write) {
  assert(linux_buffer_valid(heap, mapping, PAGE));
  assert(linux_buffer_valid(heap, APP_LIMIT - PAGE, PAGE + STACK_SIZE));
  pattern(APP_BASE, ((heap + PAGE - 1) & ~(PAGE - 1)) - APP_BASE, tag, write);
  pattern(mapping, PAGE, tag, write);
  pattern(APP_LIMIT - PAGE, PAGE + STACK_SIZE, tag, write);
}

static void rotate(void) {
  unsigned parent = APP_BASE + PAGE + 1, child = APP_BASE + 5 * PAGE - 1;
  linux_maps_begin();
  assert(map(parent, LO - PAGE, PAGE) == LO - PAGE);
  assert(map(parent, APP_LIMIT - PAGE, PAGE) == APP_LIMIT - PAGE);
  image(parent, LO - PAGE, 1, 1);
  assert(!linux_maps_fork(parent));
  image(parent, LO - PAGE, 1, 0);
  // Child execve installs a different image and sparse map.
  linux_maps_begin();
  reject_switch(child, parent, 1);
  linux_maps_reserve();
  assert(map(child, HI, PAGE) == HI);
  assert(map(child, APP_LIMIT - PAGE, PAGE) == APP_LIMIT - PAGE);
  for (unsigned i = 1; i <= 3; ++i) {
    image(child, HI, 100 + i, 1);
    assert(!linux_maps_switch(child, parent, 2));
    assert(state(HI) == 2 && linux_munmap(parent, LO, PAGE) == -22);
    image(parent, LO - PAGE, i, 0);
    parent += PAGE;
    image(parent, LO - PAGE, i + 1, 1);
    assert(!linux_maps_switch(parent, child, 0));
    assert(state(LO - PAGE) == 2 && !linux_can_grow(LO, HI));
    image(child, HI, 100 + i, 0);
    child -= PAGE;
  }
  overwrite_child();
  linux_maps_resume(parent);
  image(parent, LO - PAGE, 4, 0);
  assert(state(HI) == 2 && linux_can_grow(LO, HI));
}

static void switch_bounds(void) {
  // Two ledgers, two stacks, four mapped pages and two heaps fit exactly.
  const unsigned parent = APP_BASE + 128 * PAGE;
  const unsigned child = APP_BASE + (HI - LO) - 2 * STACK_SIZE - 6 * PAGE - (parent - APP_BASE);
  linux_maps_begin();
  assert(map(parent, LO - PAGE, PAGE) == LO - PAGE);
  assert(map(parent, APP_LIMIT - PAGE, PAGE) == APP_LIMIT - PAGE);
  image(parent, LO - PAGE, 10, 1);
  assert(!linux_maps_fork(parent));
  assert(!linux_munmap(child, LO - PAGE, PAGE));
  assert(map(child, HI, PAGE) == HI);
  image(child, HI, 20, 1);
  reject_switch(child, parent, 0);
  reject_switch(child, parent - 1, 1);
  reject_switch(UINT32_MAX, parent, 1);
  reject_switch(child + 1, parent, 1);
  assert(!linux_maps_switch(child, parent, 1));
  image(parent, LO - PAGE, 10, 0);
  image(parent, LO - PAGE, 11, 1);
  assert(map(parent, HI + PAGE, PAGE) == HI + PAGE);
  reject_switch(parent, child, 0);
  assert(!linux_munmap(parent, HI + PAGE, PAGE));
  assert(!linux_maps_switch(parent, child, 0));
  image(child, HI, 20, 0);
  linux_maps_resume(parent);
  image(parent, LO - PAGE, 11, 0);
  assert(linux_can_grow(LO, HI));

  // A parent may consume the entire reservation at fork. Its child can
  // still exit normally when even the smallest second snapshot cannot fit.
  linux_maps_begin();
  pattern(APP_BASE, MAX_HEAP - APP_BASE, 42, 1);
  assert(!linux_maps_fork(MAX_HEAP));
  overwrite_child();
  reject_switch(APP_BASE, MAX_HEAP, 1);
  linux_maps_resume(MAX_HEAP);
  pattern(APP_BASE, MAX_HEAP - APP_BASE, 42, 0);
  assert(linux_can_grow(MAX_HEAP, APP_LIMIT));
}

int main(void) {
  sparse();
  bounds();
  rotate();
  switch_bounds();
  puts("XILIANOS LINUX SNAPSHOT SWITCH PASS");
  puts("XILIANOS LINUX SNAPSHOT PASS");
}
