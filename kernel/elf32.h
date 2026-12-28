// SPDX-License-Identifier: GPL-3.0-only
#ifndef XOS_ELF32_H
#define XOS_ELF32_H
#include <stdint.h>

#define FILE_BASE 0x40000u
#define ELF_STAGE_BYTES 0x20000u
#define ELF_FILE_LIMIT 0x300000u
#define APP_BASE 0x100000u
#define APP_LIMIT 0x780000u

// The low buffer borders RAMFS. Larger files borrow the top of the idle
// app arena only until the validated segments have been installed.
static inline uint32_t elf32_stage(uint32_t size) {
  if (size > ELF_FILE_LIMIT) return 0;
  return size <= ELF_STAGE_BYTES ? FILE_BASE : (APP_LIMIT - size) & ~15u;
}

// Linux entry needs the in-memory program table for AT_PHDR. The board
// must explicitly opt into TLS after detecting the GS extension. PC builds
// also allow static TLS in ordinary Linux mode through their GDT.
enum { ELF32_NATIVE = 0, ELF32_LINUX = 1, ELF32_LINUX_TLS = 2 };
struct elf32_info {
  uint32_t entry, end, phdr, phnum;
};
const char *elf32_prepare_below(const uint8_t *image, uint32_t size, uint8_t *arena,
                               struct elf32_info *info, int mode, uint32_t limit);
const char *elf32_prepare(const uint8_t *image, uint32_t size, uint8_t *arena,
                          struct elf32_info *info, int mode);

// arena represents [APP_BASE, APP_LIMIT). All segments must end before in-arena staging.
// A non-null error string means no part of the application has been installed.
const char *elf32_load(const uint8_t *image, uint32_t size, uint8_t *arena,
                       uint32_t *entry, uint32_t *end);
#endif
