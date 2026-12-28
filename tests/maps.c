// SPDX-License-Identifier: GPL-3.0-only
#include "../kernel/linux_memory.h"
#include <assert.h>
#include <stdio.h>
#include <string.h>

#define PAGE LINUX_PAGE_SIZE
#define ARENA_BYTES (APP_LIMIT - APP_BASE)
static uint8_t *const test_arena = (uint8_t *)test_words;
static const unsigned heap = APP_BASE + 19;
static int alloc(unsigned hint, unsigned len) {
  return linux_mmap2(heap, hint, len, 3, 0x22, -1, 0);
}

// A split leaves two independent mappings even if an allocation fills
// the hole. A failed relocation must preserve data and the whole ledger.
static void remap(void) {
  const unsigned a = APP_BASE + PAGE;
  const unsigned end = APP_LIMIT - PAGE;
  linux_maps_begin();
  assert(linux_map_pages(heap, APP_BASE, ARENA_BYTES, 1, 0) == -17);
  assert((unsigned)alloc(a, PAGE * 4) == a);
  assert(!linux_munmap(heap, a + PAGE, PAGE));
  assert((unsigned)alloc(a + PAGE, PAGE) == a + PAGE);
  assert(linux_mremap(heap, a + PAGE, PAGE * 2, PAGE, 0) == -14);
  assert((unsigned)linux_mremap(heap, a + 2 * PAGE, PAGE * 2, 1, 0) == a + 2 * PAGE);
  assert(linux_mremap(heap, a + PAGE, PAGE * 2, PAGE * 3, 1) == -14);
  assert((unsigned)alloc(a + 3 * PAGE, end - a - 2 * PAGE) == a + 3 * PAGE);
  test_arena[PAGE] = 0x91;
  test_arena[2 * PAGE] = 0x92;
  assert(linux_mremap(heap, a, PAGE, 2 * PAGE, 1) == -12);
  assert(test_arena[PAGE] == 0x91 && test_arena[2 * PAGE] == 0x92);
  assert(linux_buffer_valid(heap, a, APP_LIMIT - a));
  assert(!linux_munmap(heap, end - PAGE, 2 * PAGE));
  assert((unsigned)linux_mremap(heap, a, PAGE, PAGE + 1, 1) == end - PAGE);
  assert(!linux_buffer_valid(heap, a, 1));
  assert(test_arena[end - PAGE - APP_BASE] == 0x91 && !test_arena[end - APP_BASE]);

  // A snapshot includes file/anonymous identity and mapping boundaries.
  linux_maps_begin();
  assert((unsigned)linux_map_pages(heap, a, PAGE, 1, 1) == a);
  assert((unsigned)alloc(a + PAGE, PAGE) == a + PAGE);
  assert((unsigned)alloc(a + 2 * PAGE, PAGE) == a + 2 * PAGE);
  assert(!linux_maps_fork(heap));
  assert(!linux_munmap(heap, a, PAGE * 3));
  assert((unsigned)alloc(a, PAGE * 3) == a);
  assert(linux_mremap(heap, LINUX_SAVE_BASE, PAGE, 2 * PAGE, 1) == -14);
  assert(!linux_maps_switch(heap, heap, 1));
  assert(linux_mremap(heap, a, 1, PAGE, 0) == -95);
  assert(linux_mremap(heap, a + PAGE, 2 * PAGE, PAGE, 0) == -14);
  assert(!linux_maps_switch(heap, heap, 0));
  assert((unsigned)linux_mremap(heap, a, 3 * PAGE, 1, 0) == a);
  linux_maps_resume(heap);
  assert(linux_mremap(heap, a, 1, PAGE, 0) == -95);
  assert(linux_buffer_valid(heap, a, PAGE * 3));
}

int main(void) {
  remap();
  linux_maps_begin();
  memset(test_arena, 0x55, ARENA_BYTES);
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
  test_arena[ARENA_BYTES - 1] = 0x33;
  linux_maps_begin();
  assert(!linux_buffer_valid(heap, APP_LIMIT - 1, 1));
  assert((unsigned)alloc(0, 1) == APP_LIMIT - PAGE);
  assert(!test_arena[ARENA_BYTES - 1]);
  puts("XILIANOS LINUX MAPS PASS");
}
