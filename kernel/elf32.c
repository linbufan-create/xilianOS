// SPDX-License-Identifier: GPL-3.0-only
// Single-address-space ELF32 ET_EXEC loader. No section table is needed.
#include "elf32.h"
#include <string.h>

typedef uint32_t uint;
typedef uint16_t ushort;
typedef uint8_t uchar;
#include "../third_party/xv6/elf.h"

_Static_assert(sizeof(struct elfhdr) == 52, "ELF32 header layout");
_Static_assert(sizeof(struct proghdr) == 32, "ELF32 program header layout");

enum { ET_EXEC = 2, EM_386 = 3, PT_DYNAMIC = 2, PT_INTERP = 3, PT_TLS = 7 };
enum { MAX_PHDRS = 16 };

const char *elf32_prepare(const uint8_t *image, uint32_t size, uint8_t *arena,
                          struct elf32_info *info, int require_phdr) {
  struct elfhdr h;
  struct proghdr ph[MAX_PHDRS];
  uint32_t phdr = 0;
  info->entry = 0;
  if (size < sizeof h || size > ELF_FILE_LIMIT) return "Invalid ELF size";
  uintptr_t src = (uintptr_t)image, base = (uintptr_t)arena;
  uint32_t ceiling = APP_LIMIT;
  if (src >= base && src - base < APP_LIMIT - APP_BASE) {
    ceiling = APP_BASE + (uint32_t)(src - base);
    if (size > APP_LIMIT - ceiling) return "Invalid ELF staging range";
  } else if (src < base && base - src < size) {
    return "Invalid ELF staging range";
  }
  memcpy(&h, image, sizeof h);
  if (h.magic != ELF_MAGIC || h.elf[0] != 1 || h.elf[1] != 1 ||
      h.elf[2] != 1 || h.version != 1 || h.machine != EM_386 || h.type != ET_EXEC)
    return "Expected a little-endian i386 ELF32 executable";

  if (h.ehsize != sizeof h || h.phentsize != sizeof ph[0] ||
      !h.phnum || h.phnum > MAX_PHDRS || h.phoff < sizeof h ||
      h.phoff > size || h.phnum * sizeof ph[0] > size - h.phoff)
    return "Invalid ELF program table";
  memcpy(ph, image + h.phoff, h.phnum * sizeof ph[0]);

  // Check every range before modifying SDRAM. PT_LOAD records are ordered by VA.
  uint32_t next = APP_BASE;
  int executable_entry = 0;
  for (unsigned i = 0; i < h.phnum; ++i) {
    const struct proghdr *p = &ph[i];
    if (p->type == PT_DYNAMIC || p->type == PT_INTERP || p->type == PT_TLS)
      return "Dynamic linking and TLS are unsupported";
    if (p->type != ELF_PROG_LOAD) continue;
    if (p->filesz > p->memsz || p->off > size || p->filesz > size - p->off)
      return "Invalid ELF file range";
    if (p->align > 1 && ((p->align & (p->align - 1)) ||
                         ((p->vaddr ^ p->off) & (p->align - 1))))
      return "Invalid ELF alignment";
    if (!p->memsz) continue;
    if (p->vaddr < next || p->vaddr >= ceiling || p->memsz > ceiling - p->vaddr)
      return "Invalid ELF memory range";
    // Only publish an address backed by the entire file-resident table.
    if (p->off <= h.phoff && h.phoff + h.phnum * sizeof ph[0] <= p->off + p->filesz)
      phdr = p->vaddr + (h.phoff - p->off);
    next = p->vaddr + p->memsz;
    if ((p->flags & ELF_PROG_FLAG_EXEC) && h.entry >= p->vaddr &&
        h.entry - p->vaddr < p->filesz) executable_entry = 1;
  }
  if (!executable_entry) return "Invalid ELF entry";
  if (require_phdr && !phdr) return "Linux requires mapped ELF program headers";

  for (unsigned i = 0; i < h.phnum; ++i) {
    const struct proghdr *p = &ph[i];
    if (p->type != ELF_PROG_LOAD || !p->memsz) continue;
    uint8_t *dest = arena + (p->vaddr - APP_BASE);
    memcpy(dest, image + p->off, p->filesz);
    memset(dest + p->filesz, 0, p->memsz - p->filesz);
  }
  *info = (struct elf32_info){h.entry, next, phdr, h.phnum};
  return 0;
}

const char *elf32_load(const uint8_t *image, uint32_t size, uint8_t *arena,
                       uint32_t *entry, uint32_t *end) {
  struct elf32_info info;
  const char *error = elf32_prepare(image, size, arena, &info, 0);
  *entry = info.entry;
  if (!error) *end = info.end;
  return error;
}
