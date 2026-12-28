// SPDX-License-Identifier: GPL-3.0-only
#ifndef XOS_LINUX_STACK_H
#define XOS_LINUX_STACK_H
#include "linux_abi.h"

// Prepare a complete vector page before overwriting an execve caller.
// Only the three image-specific auxv values are bound after ELF validation.
enum { LINUX_VECTOR_MAX = 16 };
struct linux_initial {
  uint32_t *aux;
  uint32_t sp;
};
int linux_stack_plan(struct linux_initial *plan, uint32_t *page,
                     int argc, const char *const *argv, int envc,
                     const char *const *envp, const char *executable);
void linux_stack_bind(const struct linux_initial *plan, const struct elf32_info *info);

// page is a separate, aligned buffer representing the top application page.
// Returns the target ESP or zero on failure.
uint32_t linux_stack(uint32_t *page, const struct elf32_info *info,
                     int argc, const char *const *argv, const char *executable);
#endif
