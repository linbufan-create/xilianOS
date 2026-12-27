// SPDX-License-Identifier: GPL-3.0-only
// Values shared by the Linux entry stack, file records and process queries.
#ifndef XOS_LINUX_ABI_H
#define XOS_LINUX_ABI_H
#include "elf32.h"

#define LINUX_PAGE_SIZE 4096u
#define LINUX_STACK_TOP 0x7f0000u
#define LINUX_STACK_PAGE (LINUX_STACK_TOP - LINUX_PAGE_SIZE)
#define LINUX_ID 1000u
#define LINUX_FD_COUNT 32
#endif
