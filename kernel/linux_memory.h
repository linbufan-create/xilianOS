// SPDX-License-Identifier: GPL-3.0-only
#ifndef XOS_LINUX_MEMORY_H
#define XOS_LINUX_MEMORY_H
#include "linux_abi.h"

// The parent and child borrow this hole until the child exits.
#define LINUX_SAVE_BASE 0x400000u
#define LINUX_SAVE_END  0x600000u
int linux_maps_fork(uint32_t heap);
void linux_maps_reserve(void);
// Switch only after both snapshots fit. On failure neither image changes.
int linux_maps_switch(uint32_t outgoing_heap, uint32_t incoming_heap, int outgoing_child);
void linux_maps_resume(uint32_t heap);
#ifdef XOS_HOST_TEST
extern uint32_t test_words[(LINUX_STACK_TOP - APP_BASE) / sizeof(uint32_t)];
#endif
void linux_maps_begin(void);
// Full profile dispatch. linux_mmap2 below remains the page allocator.
int linux_map(uint32_t heap, uint32_t hint, unsigned len, unsigned prot,
              unsigned flags, int fd, unsigned pgoff);
#define LINUX_MAP_FIXED_NOREPLACE 0x100000u
int linux_map_pages(uint32_t heap, uint32_t hint, unsigned len, int exact, int from_file);
int linux_mremap(uint32_t heap, uint32_t addr, unsigned old_len, unsigned new_len, unsigned flags);
int linux_old_mmap(uint32_t heap, uint32_t args);
int linux_mmap2(uint32_t heap, uint32_t hint, unsigned len, unsigned prot,
                unsigned flags, int fd, unsigned pgoff);
int linux_munmap(uint32_t heap, uint32_t addr, unsigned len);
int linux_can_grow(uint32_t heap, uint32_t end);
int linux_buffer_valid(uint32_t heap, uint32_t addr, unsigned len);
#endif
