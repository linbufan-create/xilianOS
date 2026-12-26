// SPDX-License-Identifier: GPL-3.0-only
#ifndef XOS_LINUX_STACK_H
#define XOS_LINUX_STACK_H
#include "elf32.h"

#define LINUX_STACK_PAGE 0x7ef000u
#define LINUX_PAGE_SIZE 4096u
// page is a separate, aligned buffer representing the top application page.
// Returns the target ESP or zero on failure.
uint32_t linux_stack(uint32_t *page, const struct elf32_info *info,
                     int argc, const char *const *argv);
#endif
