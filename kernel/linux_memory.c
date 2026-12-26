// SPDX-License-Identifier: GPL-3.0-only
// Flat SDRAM. Track ownership for syscall buffers, not CPU access control.
#include "linux_memory.h"
#include <string.h>

#define PAGE LINUX_PAGE_SIZE
#define MASK (PAGE - 1u)
#define SPAN (APP_LIMIT - APP_BASE)
static uint8_t live[SPAN / PAGE];

#ifdef XOS_HOST_TEST
uint32_t test_words[SPAN / sizeof(uint32_t)];
#define BACKING(addr) (test_words + ((addr) - APP_BASE) / sizeof(uint32_t))
#else
#define BACKING(addr) ((uint32_t *)(addr))
#endif

void linux_maps_begin(void) {
  memset(live, 0, sizeof live);
}

static unsigned index_of(uint32_t addr) {
  return (addr - APP_BASE) / PAGE;
}

static unsigned round_up(unsigned size) {
  return (size + MASK) & ~MASK;
}

// Caller supplies a non-empty range inside the arena.
static int uniform(uint32_t addr, unsigned len, unsigned state) {
  unsigned last = index_of(addr + len - 1);
  for (unsigned i = index_of(addr); i <= last; ++i)
    if (live[i] != state) return 0;
  return 1;
}

int linux_can_grow(uint32_t heap, uint32_t end) {
  return end >= heap && end <= APP_LIMIT &&
         (end == heap || uniform(heap, end - heap, 0));
}

// A syscall buffer can span adjacent heap, mapping and stack ranges.
// Check the full extent before clipping either end to the mapping arena.
int linux_buffer_valid(uint32_t heap, uint32_t addr, unsigned len) {
  if (!len) return 1;
  if (addr < APP_BASE || addr >= LINUX_STACK_TOP || len > LINUX_STACK_TOP - addr)
    return 0;
  if (addr >= APP_LIMIT) return 1;
  uint32_t end = addr + len;
  if (end > APP_LIMIT) end = APP_LIMIT;
  if (end <= heap) return 1;
  if (addr < heap) addr = heap;
  return uniform(addr, end - addr, 1);
}

static int install(uint32_t addr, unsigned size) {
  // The board SDK memset stores one byte per iteration. All pages are
  // word aligned, and the compact core handles 32-bit stores directly.
  uint32_t *words = BACKING(addr);
  for (unsigned i = 0; i < size / sizeof *words; i += 4) {
    words[i] = words[i + 1] = words[i + 2] = words[i + 3] = 0;
  }
  memset(live + index_of(addr), 1, size / PAGE);
  return (int)addr;
}

int linux_mmap2(uint32_t heap, uint32_t hint, unsigned len, unsigned prot,
                unsigned flags, int fd, unsigned pgoff) {
  // Private anonymous mappings ignore the file and page offset.
  (void)fd;
  (void)pgoff;
  if (!len || (flags & 3u) == 0 || (flags & 3u) == 3) return -22;
  if (flags != 0x22 || prot != 3) return -95; // MAP_PRIVATE|MAP_ANONYMOUS, RW
  if (len > APP_LIMIT - heap) return -12;
  unsigned size = round_up(len);
  uint32_t bottom = round_up(heap);
  hint &= ~MASK;
  if (hint >= bottom && hint <= APP_LIMIT - size && uniform(hint, size, 0))
    return install(hint, size);

  unsigned run = 0;
  for (uint32_t addr = APP_LIMIT; addr > bottom; ) {
    addr -= PAGE;
    run = live[index_of(addr)] ? 0 : run + PAGE;
    if (run == size) return install(addr, size);
  }
  return -12;
}

int linux_munmap(uint32_t heap, uint32_t addr, unsigned len) {
  // Holes are harmless. Never remove the image, heap or fixed stack.
  if (!len || (addr & MASK) || addr < heap || addr >= APP_LIMIT ||
      len > APP_LIMIT - addr) return -22;
  memset(live + index_of(addr), 0, round_up(len) / PAGE);
  return 0;
}
