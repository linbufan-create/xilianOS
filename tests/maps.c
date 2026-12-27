// SPDX-License-Identifier: GPL-3.0-only
#include "../kernel/linux_memory.h"
#include <assert.h>
#include <stdio.h>
#include <string.h>

#define PAGE LINUX_PAGE_SIZE
extern uint32_t test_words[(APP_LIMIT - APP_BASE) / sizeof(uint32_t)];
static uint8_t *const test_arena = (uint8_t *)test_words;
static const unsigned heap = APP_BASE + 19;
static int alloc(unsigned hint, unsigned len) {
  return linux_mmap2(heap, hint, len, 3, 0x22, -1, 0);
}

int main(void) {
  linux_maps_begin();
  memset(test_arena, 0x55, sizeof test_words);
  assert(alloc(0, 0) == -22);
  assert(alloc(0, UINT32_MAX) == -12);
  assert(alloc(0, APP_LIMIT - heap) == -12);
  assert(linux_mmap2(heap, 0, PAGE, 3, 2, 3, 0) == -95);
  assert(linux_mmap2(heap, 0, PAGE, 3, 0x21, -1, 0) == -95);
  assert(linux_mmap2(heap, 0, PAGE, 3, 0x32, -1, 0) == -95);
  assert(linux_mmap2(heap, 0, PAGE, 1, 0x22, -1, 0) == -95);
  assert(linux_can_grow(heap, APP_LIMIT));
  assert(linux_buffer_valid(heap, 0, 0));
  assert(!linux_buffer_valid(heap, APP_BASE - 1, 1));
  assert(!linux_buffer_valid(heap, UINT32_MAX, 2));
  assert(linux_buffer_valid(heap, heap - 1, 1));
  assert(!linux_buffer_valid(heap, heap - 1, 2));
  assert(!linux_buffer_valid(heap, APP_LIMIT - 1, 2));
  assert(linux_buffer_valid(APP_LIMIT, APP_LIMIT - 1, 2));
  assert(linux_buffer_valid(heap, LINUX_STACK_TOP - 1, 1));
  assert(!linux_buffer_valid(heap, LINUX_STACK_TOP - 1, 2));
  unsigned base = alloc(UINT32_MAX, 2 * PAGE + 1);
  assert(base == APP_LIMIT - 3 * PAGE);
  for (unsigned i = base; i < APP_LIMIT; ++i) assert(!test_arena[i - APP_BASE]);
  assert(test_arena[base - APP_BASE - 1] == 0x55);
  assert(linux_buffer_valid(heap, APP_LIMIT - 1, 2));
  assert(linux_buffer_valid(base, base - 1, 2));
  assert(!linux_buffer_valid(base - 1, base - 1, 2));
  assert(linux_can_grow(heap, base) && !linux_can_grow(heap, base + 1));
  assert(linux_buffer_valid(heap, base, 3 * PAGE) && !linux_buffer_valid(heap, base, UINT32_MAX));
  assert(linux_munmap(heap, APP_BASE, PAGE) == -22);
  assert(linux_munmap(heap, APP_LIMIT, 1) == -22);
  assert(linux_munmap(heap, base, 0) == -22);
  assert(linux_munmap(heap, base, 3 * PAGE + 1) == -22);
  assert(linux_munmap(heap, base + 1, PAGE) == -22);
  assert(linux_buffer_valid(heap, base, 3 * PAGE));
  assert(!linux_munmap(heap, base + PAGE, 1));
  assert(!linux_munmap(heap, base + PAGE, 1));
  assert(!linux_buffer_valid(heap, base, 3 * PAGE));
  assert(!linux_buffer_valid(heap, base + PAGE - 1, 2));
  assert(linux_buffer_valid(heap, base, PAGE) && linux_buffer_valid(heap, base + 2 * PAGE, PAGE));
  assert((unsigned)alloc(base, PAGE) == base + PAGE);
  assert(linux_buffer_valid(heap, base, 3 * PAGE));
  unsigned first = APP_BASE + PAGE;
  assert((unsigned)alloc(first + 32, 1) == first);
  assert((unsigned)alloc(0, base - first - PAGE) == first + PAGE);
  assert(alloc(0, 1) == -12);
  assert(linux_buffer_valid(heap, first, APP_LIMIT - first));
  assert(!linux_munmap(heap, first, APP_LIMIT - first));
  assert(linux_can_grow(heap, APP_LIMIT));
  assert((unsigned)alloc(0, 1) == APP_LIMIT - PAGE);
  test_arena[sizeof test_words - 1] = 0x33;
  linux_maps_begin();
  assert(!linux_buffer_valid(heap, APP_LIMIT - 1, 1));
  assert((unsigned)alloc(0, 1) == APP_LIMIT - PAGE);
  assert(!test_arena[sizeof test_words - 1]);
  puts("XILIANOS LINUX MAPS PASS");
}
