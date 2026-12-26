// SPDX-License-Identifier: GPL-3.0-only
#ifndef XOS_LINUX_MEMORY_H
#define XOS_LINUX_MEMORY_H
#include "linux_abi.h"

void linux_maps_begin(void);
int linux_mmap2(uint32_t heap, uint32_t hint, unsigned len, unsigned prot,
                unsigned flags, int fd, unsigned pgoff);
int linux_munmap(uint32_t heap, uint32_t addr, unsigned len);
int linux_can_grow(uint32_t heap, uint32_t end);
int linux_buffer_valid(uint32_t heap, uint32_t addr, unsigned len);
#endif
