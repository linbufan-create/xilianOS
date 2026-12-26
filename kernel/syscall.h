// SPDX-License-Identifier: GPL-3.0-only
#ifndef XOS_KERNEL_SYSCALL_H
#define XOS_KERNEL_SYSCALL_H
#include <stdint.h>
void syscall_gate(void);
void syscall_begin(uint32_t end, int linux_abi);
void console_write(const char *buf, unsigned count);
#endif
