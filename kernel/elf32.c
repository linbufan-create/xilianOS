// SPDX-License-Identifier: GPL-3.0-only
// ELF32 ET_EXEC and Linux-only relocation-free PIE. No section table needed.
#include "elf32.h"
#include <string.h>

typedef uint32_t uint;
typedef uint16_t ushort;
typedef uint8_t uchar;
#include "../third_party/xv6/elf.h"

_Static_assert(sizeof(struct elfhdr) == 52, "ELF32 header layout");
_Static_assert(sizeof(struct proghdr) == 32, "ELF32 program header layout");

enum { ET_EXEC = 2, ET_DYN = 3, EM_386 = 3, PT_DYNAMIC = 2, PT_INTERP = 3, PT_TLS = 7 };
enum { MAX_PHDRS = 16, MAX_DYNAMIC = 16 };

static int aligned(const struct proghdr *p, uint32_t bias) {
  uint32_t mask = p->align - 1;
  return p->align <= 1 || (!(p->align & mask) && !(((p->vaddr ^ p->off) | bias) & mask));
}

// Call only after all PT_LOAD ranges pass. Both views must name the same bytes.
static int file_mapping(const struct proghdr *ph, unsigned n, const struct proghdr *d) {
  for (unsigned i = 0; i < n; ++i) {
    const struct proghdr *p = &ph[i];
    if (p->type != ELF_PROG_LOAD || d->off < p->off) continue;
    uint32_t delta = d->off - p->off;
    if (delta <= p->filesz && d->filesz <= p->filesz - delta &&
        d->vaddr == p->vaddr + delta) return 1;
  }
  return 0;
}

// A static libc finds the template via AT_PHDR and creates its own TLS block.
// Only initialized bytes need a mapping. LLD may put pure .tbss in a gap.
static int static_tls(const struct proghdr *ph, unsigned n, const struct proghdr *t,
                      uint32_t size, uint32_t ceiling, uint32_t phdr) {
  enum { PT_PHDR = 6, MAX_TLS_SIZE = 65536, MAX_TLS_ALIGN = 4096 };
  if (!t->memsz || t->memsz > MAX_TLS_SIZE || t->filesz > t->memsz ||
      t->off > size || t->vaddr < APP_BASE || t->vaddr >= ceiling ||
      t->memsz > ceiling - t->vaddr || !t->align || t->align > MAX_TLS_ALIGN ||
      !aligned(t, 0) || (t->vaddr & (t->align - 1))) return 0;
  // musl can derive the load bias by subtracting PT_PHDR.p_vaddr from AT_PHDR.
  for (unsigned i = 0; i < n; ++i)
    if (ph[i].type == PT_PHDR && ph[i].vaddr != phdr) return 0;
  return !t->filesz || file_mapping(ph, n, t);
}

// LLD emits PT_DYNAMIC even for -pie --no-dynamic-linker with no relocations.
// Accept only inert metadata. Never follow a guest pointer or invoke a linker.
static int static_pie(const uint8_t *image, const struct proghdr *ph, unsigned n,
                      const struct proghdr *d) {
  enum { DT_HASH = 4, DT_STRTAB = 5, DT_SYMTAB = 6, DT_STRSZ = 10, DT_SYMENT = 11,
         DT_DEBUG = 21, DT_GNU_HASH = 0x6ffffef5, DT_FLAGS_1 = 0x6ffffffb,
         DF_1_PIE = 0x08000000 };
  if (d->filesz != d->memsz || d->filesz < 16 || d->filesz > MAX_DYNAMIC * 8 ||
      (d->filesz & 7) || !aligned(d, APP_BASE) || !file_mapping(ph, n, d)) return 0;
  int pie = 0, terminated = 0;
  for (uint32_t off = 0; off < d->filesz; off += 8) {
    uint32_t pair[2];
    memcpy(pair, image + d->off + off, sizeof pair);
    if (!pair[0] && !pair[1]) { terminated = 1; continue; }
    if (terminated) return 0;
    switch (pair[0]) {
      case DT_FLAGS_1:
        if (pie || pair[1] != DF_1_PIE) return 0;
        pie = 1;
        break;
      case DT_SYMENT: if (pair[1] != 16) return 0; break;
      case DT_DEBUG: if (pair[1]) return 0; break;
      case DT_HASH: case DT_STRTAB: case DT_SYMTAB: case DT_STRSZ: case DT_GNU_HASH:
        break;
      default: return 0; // Includes DT_NEEDED and all relocation formats.
    }
  }
  return pie && terminated;
}

const char *elf32_prepare(const uint8_t *image, uint32_t size, uint8_t *arena,
                          struct elf32_info *info, int mode) {
  int require_phdr = mode != ELF32_NATIVE;
#ifdef XOS_PC
  if (mode == ELF32_LINUX) mode = ELF32_LINUX_TLS;
#endif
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
  uint32_t bias = require_phdr && h.type == ET_DYN ? APP_BASE : 0;
  if (h.magic != ELF_MAGIC || h.elf[0] != 1 || h.elf[1] != 1 ||
      h.elf[2] != 1 || h.version != 1 || h.machine != EM_386 ||
      (h.type != ET_EXEC && !bias))
    return "Expected a little-endian i386 ELF32 executable";

  if (h.ehsize != sizeof h || h.phentsize != sizeof ph[0] ||
      !h.phnum || h.phnum > MAX_PHDRS || h.phoff < sizeof h ||
      h.phoff > size || h.phnum * sizeof ph[0] > size - h.phoff)
    return "Invalid ELF program table";
  memcpy(ph, image + h.phoff, h.phnum * sizeof ph[0]);

  // Compare unbased addresses, so applying the bias can never wrap. PT_LOAD
  // records must be ordered by VA. Check everything before modifying SDRAM.
  uint32_t next = APP_BASE - bias;
  ceiling -= bias;
  const struct proghdr *dynamic = NULL;
  const struct proghdr *tls = NULL;
  int executable_entry = 0;
  for (unsigned i = 0; i < h.phnum; ++i) {
    const struct proghdr *p = &ph[i];
    if (bias && p->type == PT_DYNAMIC && !dynamic) {
      dynamic = p;
      continue;
    }
    if (mode == ELF32_LINUX_TLS && h.type == ET_EXEC && p->type == PT_TLS && !tls) {
      tls = p;
      continue;
    }
    if (p->type == PT_DYNAMIC || p->type == PT_INTERP || p->type == PT_TLS)
      return "Dynamic linking and TLS are unsupported";
    if (p->type != ELF_PROG_LOAD) continue;
    if (p->filesz > p->memsz || p->off > size || p->filesz > size - p->off)
      return "Invalid ELF file range";
    if (!aligned(p, bias)) return "Invalid ELF alignment";
    if (bias && !next && (p->vaddr || p->off || !p->memsz))
      return "Invalid PIE origin";
    if (!p->memsz) continue;
    if (p->vaddr < next || p->vaddr >= ceiling || p->memsz > ceiling - p->vaddr)
      return "Invalid ELF memory range";
    // Only publish an address backed by the entire file-resident table.
    if ((!bias || !next) && p->off <= h.phoff &&
        h.phoff + h.phnum * sizeof ph[0] <= p->off + p->filesz)
      phdr = bias + p->vaddr + (h.phoff - p->off);
    next = p->vaddr + p->memsz;
    if ((p->flags & ELF_PROG_FLAG_EXEC) && h.entry >= p->vaddr &&
        h.entry - p->vaddr < p->filesz) executable_entry = 1;
  }
  if (!executable_entry || (bias && !h.entry)) return "Invalid ELF entry";
  if (require_phdr && !phdr) return "Linux requires mapped ELF program headers";
  if (dynamic && !static_pie(image, ph, h.phnum, dynamic))
    return "Invalid or unsupported PIE dynamic table";
  if (tls && !static_tls(ph, h.phnum, tls, size, ceiling, phdr))
    return "Invalid static TLS template";

  for (unsigned i = 0; i < h.phnum; ++i) {
    const struct proghdr *p = &ph[i];
    if (p->type != ELF_PROG_LOAD || !p->memsz) continue;
    uint8_t *dest = arena + (p->vaddr + bias - APP_BASE);
    memcpy(dest, image + p->off, p->filesz);
    memset(dest + p->filesz, 0, p->memsz - p->filesz);
  }
  *info = (struct elf32_info){h.entry + bias, next + bias, phdr, h.phnum};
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
