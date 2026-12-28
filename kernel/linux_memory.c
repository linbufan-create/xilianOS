// SPDX-License-Identifier: GPL-3.0-only
// Flat SDRAM. Track ownership for syscall buffers, not CPU access control.
#include "linux_memory.h"
#include <string.h>

#define PAGE LINUX_PAGE_SIZE
#define MASK (PAGE - 1u)
#define SPAN (APP_LIMIT - APP_BASE)
// Low bits are occupancy. A file copy and an anonymous page both belong
// to the guest. Preserve type and allocation boundaries across switches.
#ifdef XOS_SMALL_MAPS
enum { MAPPED = 1, RESERVED = 2, OWNER = 0xff, FIRST = 0, FILE_COPY = 0, EXACT = 0 };
#else
enum { MAPPED = 1, RESERVED = 2, OWNER = 3, FIRST = 4, FILE_COPY = 8,
       EXACT = LINUX_MAP_FIXED_NOREPLACE };
#endif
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
    if ((live[i] & OWNER) != state) return 0;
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
  return uniform(addr, end - addr, MAPPED);
}

static int install(uint32_t addr, unsigned size, unsigned kind) {
  // The board SDK memset stores one byte per iteration. All pages are
  // word aligned, and the compact core handles 32-bit stores directly.
  uint32_t *words = BACKING(addr);
  for (unsigned i = 0; i < size / sizeof *words; i += 4) {
    words[i] = words[i + 1] = words[i + 2] = words[i + 3] = 0;
  }
  memset(live + index_of(addr), MAPPED | (kind & FILE_COPY), size / PAGE);
  live[index_of(addr)] |= kind & FIRST;
  return (int)addr;
}

int linux_mmap2(uint32_t heap, uint32_t hint, unsigned len, unsigned prot,
                unsigned flags, int fd, unsigned pgoff) {
  // Private anonymous mappings ignore the file and page offset.
  (void)fd;
  (void)pgoff;
  if (!len || (flags & 3u) == 0 || (flags & 3u) == 3) return -22;
  if ((flags & ~EXACT) != 0x22 || prot != 3) return -95;
  return linux_map_pages(heap, hint, len, flags & EXACT, 0);
}

int linux_map_pages(uint32_t heap, uint32_t hint, unsigned len, int exact, int from_file) {
  if (!EXACT) exact = 0;
  if (!len || (exact && (hint & MASK))) return -22;
  // An exact in-arena request that covers the image is a collision too.
  if (len > APP_LIMIT - (exact ? APP_BASE : heap)) return -12;
  unsigned kind = FIRST | (from_file ? FILE_COPY : 0);
  unsigned size = round_up(len);
  uint32_t bottom = round_up(heap);
  hint &= ~MASK;
  if (exact && (hint < APP_BASE || hint > APP_LIMIT - size)) return -12;
  if (hint >= bottom && hint <= APP_LIMIT - size && uniform(hint, size, 0))
    return install(hint, size, kind);
  if (exact) return -17; // EEXIST, including the fork reservation.

  unsigned run = 0;
  for (uint32_t addr = APP_LIMIT; addr > bottom; ) {
    addr -= PAGE;
    run = live[index_of(addr)] ? 0 : run + PAGE;
    if (run == size) return install(addr, size, kind);
  }
  return -12;
}

int linux_munmap(uint32_t heap, uint32_t addr, unsigned len) {
  // Holes are harmless. Never remove the image, heap or fixed stack.
  if (!len || (addr & MASK) || addr < heap || addr >= APP_LIMIT ||
      len > APP_LIMIT - addr) return -22;
  if (addr < LINUX_SAVE_END && addr + len > LINUX_SAVE_BASE &&
      live[index_of(LINUX_SAVE_BASE)] == RESERVED) return -22;
  unsigned size = round_up(len);
  memset(live + index_of(addr), 0, size / PAGE);
  // A later allocation can fill the gap. Do not merge it with the tail.
  if (addr + size < APP_LIMIT && (live[index_of(addr + size)] & MAPPED))
    live[index_of(addr + size)] |= FIRST;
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
  memset(live + index_of(LINUX_SAVE_BASE), RESERVED, SAVE_BYTES / PAGE);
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

// Resize one contiguous part of an anonymous mapping. File snapshots
// have no backing descriptor from which to fetch an extension.
int linux_mremap(uint32_t heap, uint32_t addr, unsigned old_len, unsigned new_len, unsigned flags) {
  enum { MAYMOVE = 1, FIXED = 2, DONTUNMAP = 4 };
  if ((addr & MASK) || !old_len || !new_len || (flags & ~(MAYMOVE | FIXED | DONTUNMAP)))
    return -22;
  if (flags & (FIXED | DONTUNMAP)) return (flags & MAYMOVE) ? -95 : -22;
  if (addr < heap || addr >= APP_LIMIT || old_len > APP_LIMIT - addr) return -14;
  if (new_len > APP_LIMIT - heap) return -12;
  unsigned old = round_up(old_len), size = round_up(new_len);
  unsigned first = index_of(addr);
  for (unsigned i = first; i < first + old / PAGE; ++i) {
    if (!(live[i] & MAPPED) || (i != first && (live[i] & FIRST))) return -14;
  }
  if (live[first] & FILE_COPY) return -95;
  if (size <= old) {
    if (size < old) linux_munmap(heap, addr + size, old - size);
    return (int)addr;
  }
  if (size <= APP_LIMIT - addr && uniform(addr + old, size - old, 0)) {
    install(addr + old, size - old, 0);
    return (int)addr;
  }
  if (!(flags & MAYMOVE)) return -12;

  // Reserve a disjoint destination before touching any old pages.
  int dest = linux_map_pages(heap, 0, size, 0, 0);
  if (dest < 0) return dest;
  for (unsigned off = 0; off < old; off += PAGE)
    copy_page(BACKING(dest + off), BACKING(addr + off));
  linux_munmap(heap, addr, old);
  return dest;
}

// Each ledger is one page. Parent data follows the low ledger upwards,
// child data follows the high ledger downwards. Skip the reservation itself.
static void snapshot_pages(uint32_t heap, int child, int restore) {
  unsigned next = child ? LINUX_SAVE_END - PAGE : LINUX_SAVE_BASE;
  if (restore) memcpy(live, BACKING(next), sizeof live);
  else memcpy(BACKING(next), live, sizeof live);
  for (unsigned addr = APP_BASE; addr < LINUX_STACK_TOP; addr += PAGE) {
    if (addr >= heap && addr < APP_LIMIT && !(live[index_of(addr)] & MAPPED)) continue;
    next = child ? next - PAGE : next + PAGE;
    if (restore) copy_page(BACKING(addr), BACKING(next));
    else copy_page(BACKING(next), BACKING(addr));
  }
}

static int save_image(uint32_t heap, int child, unsigned available) {
  if (heap < APP_BASE || heap > LINUX_SAVE_BASE) return -12;
  unsigned needed = PAGE + round_up(heap) - APP_BASE + LINUX_STACK_TOP - APP_LIMIT;
  for (unsigned i = 0; i < sizeof live; ++i)
    if (live[i] & MAPPED) needed += PAGE;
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
      !uniform(LINUX_SAVE_BASE, SAVE_BYTES, RESERVED)) return -12;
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
