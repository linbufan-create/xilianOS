// SPDX-License-Identifier: GPL-3.0-only
#ifndef XOS_LINUX_MEMORY_H
#define XOS_LINUX_MEMORY_H
#include "linux_abi.h"

// Full Linux kernels borrow this hole only while the child is running.
#define LINUX_SAVE_BASE 0x400000u
#define LINUX_SAVE_END  0x600000u
int linux_maps_fork(uint32_t heap);
void linux_maps_reserve(void);
void linux_maps_resume(uint32_t heap);
#ifdef XOS_HOST_TEST
extern uint32_t test_words[(LINUX_STACK_TOP - APP_BASE) / sizeof(uint32_t)];
#endif
void linux_maps_begin(void);
int linux_mmap2(uint32_t heap, uint32_t hint, unsigned len, unsigned prot,
                unsigned flags, int fd, unsigned pgoff);
int linux_munmap(uint32_t heap, uint32_t addr, unsigned len);
int linux_can_grow(uint32_t heap, uint32_t end);
int linux_buffer_valid(uint32_t heap, uint32_t addr, unsigned len);
#endif
