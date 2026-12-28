// SPDX-License-Identifier: GPL-3.0-only
// ELF32 ET_EXEC and Linux-only static PIE. No section table needed.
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

#ifndef XOS_NO_PIE_REL
// Linux leaves relative fixups to the executable's startup code. Only inspect
// file bytes here. No relocation or segment write is allowed on rejection.
struct rel_info { uint32_t addr, size, ent, count; };

static int relative_table(const uint8_t *image, const struct proghdr *ph, unsigned n,
                          const struct proghdr *d, const struct rel_info *r) {
  enum { R_386_RELATIVE = 8, MAX_REL = 1024 };
  if (!r->addr || (r->addr & 3) || r->ent != 8 || !r->size || (r->size & 7) ||
      r->size > 8 * MAX_REL || (r->count && r->count != r->size / 8)) return 0;
  // PT_LOAD ranges are already ordered and bounded. Translate VA to a file
  // offset through a single immutable segment, never through the arena.
  const uint8_t *table = NULL;
  for (unsigned i = 0; i < n; ++i) {
    const struct proghdr *p = &ph[i];
    if (p->type != ELF_PROG_LOAD || !(p->flags & ELF_PROG_FLAG_READ) ||
        (p->flags & ELF_PROG_FLAG_WRITE) || r->addr < p->vaddr) continue;
    uint32_t delta = r->addr - p->vaddr;
    if (delta <= p->filesz && r->size <= p->filesz - delta)
      table = image + p->off + delta;
  }
  if (!table || (r->addr < d->vaddr + d->filesz && d->vaddr < r->addr + r->size))
    return 0;
  unsigned segment = 0;
  uint32_t previous = 0;
  for (uint32_t pos = 0; pos < r->size; pos += 8) {
    uint32_t rel[2];
    memcpy(rel, table + pos, sizeof rel);
    uint32_t target = rel[0];
    // Strictly increasing aligned words prevent duplicate or partial writes.
    if (rel[1] != R_386_RELATIVE || (target & 3) || target <= previous) return 0;
    previous = target;
    while (segment < n && (ph[segment].type != ELF_PROG_LOAD ||
           !ph[segment].memsz || target >= ph[segment].vaddr + ph[segment].memsz))
      ++segment;
    if (segment == n) return 0;
    const struct proghdr *p = &ph[segment];
    if (!p->vaddr || !(p->flags & ELF_PROG_FLAG_WRITE) || (p->flags & ELF_PROG_FLAG_EXEC) ||
        target < p->vaddr || p->memsz - (target - p->vaddr) < 4 ||
        (target < d->vaddr + d->filesz && d->vaddr < target + 4)) return 0;
  }
  return 1;
}
#endif

// LLD also emits PT_DYNAMIC for static PIE without any relocations.
static int static_pie(const uint8_t *image, const struct proghdr *ph, unsigned n,
                      const struct proghdr *d) {
  enum { DT_HASH = 4, DT_STRTAB = 5, DT_SYMTAB = 6, DT_STRSZ = 10, DT_SYMENT = 11,
         DT_DEBUG = 21, DT_GNU_HASH = 0x6ffffef5, DT_FLAGS_1 = 0x6ffffffb,
         DF_1_PIE = 0x08000000 };
  if (d->filesz != d->memsz || d->filesz < 16 || d->filesz > MAX_DYNAMIC * 8 ||
      (d->filesz & 7) || !aligned(d, APP_BASE) || !file_mapping(ph, n, d)) return 0;
#ifndef XOS_NO_PIE_REL
  enum { DT_REL = 17, DT_RELSZ = 18, DT_RELENT = 19, DT_RELCOUNT = 0x6ffffffa };
  struct rel_info rel = {0};
#endif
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
#ifndef XOS_NO_PIE_REL
      case DT_REL: case DT_RELSZ: case DT_RELENT: case DT_RELCOUNT: {
        uint32_t *slot = pair[0] == DT_REL ? &rel.addr : pair[0] == DT_RELSZ ? &rel.size :
                         pair[0] == DT_RELENT ? &rel.ent : &rel.count;
        if (*slot || !pair[1]) return 0;
        *slot = pair[1];
        break;
      }
#endif
      default: return 0; // Includes DT_NEEDED, DT_RELA, DT_RELR and PLT metadata.
    }
  }
#ifndef XOS_NO_PIE_REL
  if ((rel.addr || rel.size || rel.ent || rel.count) && !relative_table(image, ph, n, d, &rel))
    return 0;
#endif
  return pie && terminated;
}

const char *elf32_prepare(const uint8_t *image, uint32_t size, uint8_t *arena,
                          struct elf32_info *info, int mode) {
  return elf32_prepare_below(image, size, arena, info, mode, APP_LIMIT);
}

const char *elf32_prepare_below(const uint8_t *image, uint32_t size, uint8_t *arena,
                               struct elf32_info *info, int mode, uint32_t limit) {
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
  // A fork child must leave the suspended parent intact even on a BSS-only load.
  if (limit < APP_BASE) return "Invalid ELF memory range";
  if (limit < ceiling) ceiling = limit;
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
