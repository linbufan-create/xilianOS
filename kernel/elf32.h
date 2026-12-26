// SPDX-License-Identifier: GPL-3.0-only
#ifndef XOS_ELF32_H
#define XOS_ELF32_H
#include <stdint.h>

#define FILE_BASE 0x40000u
#define ELF_FILE_LIMIT 0x20000u
#define APP_BASE 0x100000u
#define APP_LIMIT 0x780000u

// Linux entry needs the in-memory program table for AT_PHDR.
struct elf32_info {
  uint32_t entry, end, phdr, phnum;
};
const char *elf32_prepare(const uint8_t *image, uint32_t size, uint8_t *arena,
                          struct elf32_info *info, int require_phdr);

// image and arena must be disjoint. arena represents [APP_BASE, APP_LIMIT).
// A non-null error string means no part of the application has been installed.
const char *elf32_load(const uint8_t *image, uint32_t size, uint8_t *arena,
                       uint32_t *entry, uint32_t *end);
#endif
