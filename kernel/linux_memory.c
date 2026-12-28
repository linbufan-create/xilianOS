// SPDX-License-Identifier: GPL-3.0-only
// Flat SDRAM. Track ownership for syscall buffers, not CPU access control.
#include "linux_memory.h"
#include <string.h>

#define PAGE LINUX_PAGE_SIZE
#define MASK (PAGE - 1u)
#define SPAN (APP_LIMIT - APP_BASE)
static uint8_t live[SPAN / PAGE];

#ifdef XOS_HOST_TEST
uint32_t test_words[(LINUX_STACK_TOP - APP_BASE) / sizeof(uint32_t)];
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
  if (addr < LINUX_SAVE_END && addr + len > LINUX_SAVE_BASE &&
      live[index_of(LINUX_SAVE_BASE)] == 2) return -22;
  memset(live + index_of(addr), 0, round_up(len) / PAGE);
  return 0;
}

// Save the page ledger separately from the guest image. Neither task can
// release this storage with munmap, map it or pass it as a syscall buffer.
// Direct loads and stores are still trusted on both flat-memory targets.
#define SAVE_BYTES (LINUX_SAVE_END - LINUX_SAVE_BASE)
_Static_assert(sizeof live <= PAGE, "snapshot ledger");
_Static_assert(LINUX_SAVE_BASE >= APP_BASE && LINUX_SAVE_END <= APP_LIMIT &&
               !((LINUX_SAVE_BASE | LINUX_SAVE_END) & MASK), "snapshot area");

// Only the suspended image is authoritative between switches. An execve
// replaces the active ledger with linux_maps_begin but must keep this state.
static struct {
  uint32_t heap;
  unsigned bytes;
  int child;
} suspended;

void linux_maps_reserve(void) {
  memset(live + index_of(LINUX_SAVE_BASE), 2, SAVE_BYTES / PAGE);
}

static void copy_page(uint32_t *dest, const uint32_t *src) {
  // The compact core has no REP MOVS. Keep these as aligned word accesses.
  for (unsigned i = 0; i < PAGE / sizeof *src; i += 4) {
    dest[i] = src[i];
    dest[i+1] = src[i+1];
    dest[i+2] = src[i+2];
    dest[i+3] = src[i+3];
  }
}

// Each ledger is one page. Parent data follows the low ledger upwards,
// child data follows the high ledger downwards. Skip the reservation itself.
static void snapshot_pages(uint32_t heap, int child, int restore) {
  unsigned next = child ? LINUX_SAVE_END - PAGE : LINUX_SAVE_BASE;
  if (restore) memcpy(live, BACKING(next), sizeof live);
  else memcpy(BACKING(next), live, sizeof live);
  for (unsigned addr = APP_BASE; addr < LINUX_STACK_TOP; addr += PAGE) {
    if (addr >= heap && addr < APP_LIMIT && live[index_of(addr)] != 1) continue;
    next = child ? next - PAGE : next + PAGE;
    if (restore) copy_page(BACKING(addr), BACKING(next));
    else copy_page(BACKING(next), BACKING(addr));
  }
}

static int save_image(uint32_t heap, int child, unsigned available) {
  if (heap < APP_BASE || heap > LINUX_SAVE_BASE) return -12;
  unsigned needed = PAGE + round_up(heap) - APP_BASE + LINUX_STACK_TOP - APP_LIMIT;
  for (unsigned i = 0; i < sizeof live; ++i)
    if (live[i] == 1) needed += PAGE;
  if (needed > available) return -12;
  snapshot_pages(heap, child, 0);
  suspended.heap = heap;
  suspended.bytes = needed;
  suspended.child = child;
  return 0;
}

int linux_maps_fork(uint32_t heap) {
  if (!uniform(LINUX_SAVE_BASE, SAVE_BYTES, 0) || save_image(heap, 0, SAVE_BYTES)) return -12;
  linux_maps_reserve();
  return 0;
}

int linux_maps_switch(uint32_t outgoing_heap, uint32_t incoming_heap, int outgoing_child) {
  outgoing_child = !!outgoing_child;
  if (!suspended.bytes || incoming_heap != suspended.heap || outgoing_child == suspended.child ||
      !uniform(LINUX_SAVE_BASE, SAVE_BYTES, 2)) return -12;
  // Keep the incoming snapshot intact until the outgoing copy is complete.
  if (save_image(outgoing_heap, outgoing_child, SAVE_BYTES - suspended.bytes)) return -12;
  snapshot_pages(incoming_heap, !outgoing_child, 1);
  linux_maps_reserve();
  return 0;
}

void linux_maps_resume(uint32_t heap) {
  snapshot_pages(heap, 0, 1);
  memset(live + index_of(LINUX_SAVE_BASE), 0, SAVE_BYTES / PAGE);
  suspended.bytes = 0;
}
