// SPDX-License-Identifier: GPL-3.0-only
// Explicit i386 interpreter for trusted, freestanding PIEs on flat XilianOS.
// One sibling DSO, eager REL binding, no libc startup, TLS or constructors.
#include "tool.h"
typedef unsigned uint;
typedef unsigned short ushort;
typedef unsigned char uchar;
#include "../../third_party/xv6/elf.h"

enum { LIMIT = 65536, MAX_PH = 16, MAX_SYM = 256, MAX_REL = 256 };
enum { PT_DYNAMIC = 2, PT_INTERP = 3, PT_NOTE = 4, PT_PHDR = 6,
       PT_GNU_STACK = 0x6474e551, PT_GNU_RELRO = 0x6474e552 };
enum { NEEDED = 1, PLTRELSZ = 2, PLTGOT = 3, HASH = 4, STRTAB = 5, SYMTAB = 6,
       STRSZ = 10, SYMENT = 11, SONAME = 14, REL = 17, RELSZ = 18, RELENT = 19,
       PLTREL = 20, DEBUG = 21, JMPREL = 23, BIND_NOW = 24, FLAGS = 30 };
enum { R_GLOB_DAT = 6, R_JMP_SLOT = 7, R_RELATIVE = 8 };
struct symbol {
  uint name, value, size;
  uchar info, other;
  ushort section;
};
struct pair { uint a, b; };
struct object {
  uchar data[LIMIT] __attribute__((aligned(4096)));
  struct proghdr ph[MAX_PH];
  uint count, entry, phdr, tags[FLAGS+1], nsyms;
  uint dynamic, dyn_end, relcount;
  const char *strings;
  const struct symbol *symbols;
};
static struct object app, lib;
static uchar file[LIMIT] __attribute__((aligned(4)));

static int same(const char *a, const char *b) {
  if (!a || !b) return 0;
  while (*a && *a == *b) ++a, ++b;
  return *a == *b;
}

static int read_file(const char *path) {
  int fd = call(5, PTR(path), 0, 0);
  if (fd < 0) return 0;
  int size = call(19, fd, 0, 2);
  if (size < 52 || size > LIMIT || call(19, fd, 0, 0)) size = 0;
  for (int off = 0; off < size;) {
    int n = size - off;
    int rc = call(3, fd, PTR(file + off), n > 4096 ? 4096 : n);
    if (rc == -4) continue;
    if (rc <= 0) { size = 0; break; }
    off += rc;
  }
  call(6, fd, 0, 0);
  return size;
}

// Tables and code must be file-backed and immutable. Only writable LOADs
// (including their zero-filled tails) can receive relocation writes.
static void *range(struct object *o, uint addr, uint n, uint flags) {
  for (uint i = 0; i < o->count; ++i) {
    struct proghdr *p = &o->ph[i];
    if (p->type != ELF_PROG_LOAD || addr < p->vaddr) continue;
    if (flags && p->flags != flags) continue;
    uint size = flags == 4 || flags == 5 ? p->filesz : p->memsz;
    uint delta = addr - p->vaddr;
    if (delta < size && n <= size - delta) return o->data + addr;
  }
  return 0;
}

static const char *name_at(struct object *o, uint pos) {
  if (!pos || pos >= o->tags[STRSZ] || !o->strings[pos]) return 0;
  return o->strings + pos; // The whole table ends with a checked NUL.
}

static int tables(struct object *o, const struct proghdr *d, int main) {
  if (!d || (d->vaddr & 3) || (d->filesz & 7) || d->filesz != d->memsz ||
      !d->filesz || d->filesz > 512) return 0;
  const struct pair *dyn = range(o, d->vaddr, d->filesz, 6);
  if (!dyn) return 0;
  o->dynamic = d->vaddr;
  o->dyn_end = d->vaddr + d->filesz;
  uint *t = o->tags;
  uchar seen[FLAGS+2];
  for (uint i = 0; i < sizeof seen; ++i) seen[i] = 0;
  for (uint i = 0; ; ++i) {
    if (i == d->filesz / 8) return 0;
    uint key = dyn[i].a, val = dyn[i].b;
    if (!key) break;
    if (key == 0x6ffffffa) { // DT_RELCOUNT: leading R_386_RELATIVE records
      if (!val || o->relcount) return 0;
      o->relcount = val;
      continue;
    }
    if (key == 0x6ffffffb) { // DT_FLAGS_1: PIE and NOW only
      if (seen[FLAGS+1] || (val & ~(main ? 0x08000001u : 1u))) return 0;
      seen[FLAGS+1] = 1;
      continue;
    }
    switch (key) {
    case HASH: case STRTAB: case SYMTAB: case STRSZ: case SYMENT:
    case PLTGOT: case PLTREL: case PLTRELSZ: case JMPREL:
    case REL: case RELSZ: case RELENT: case BIND_NOW: case FLAGS: break;
    case DEBUG: if (!main || val) return 0; break;
    case NEEDED: if (!main || !val) return 0; break;
    case SONAME: if (main || !val) return 0; break;
    default: return 0;
    }
    if (seen[key]) return 0;
    seen[key] = 1;
    t[key] = val;
  }
  if ((t[FLAGS] & ~8u) || t[SYMENT] != 16 || !t[STRSZ] ||
      ((t[HASH] | t[SYMTAB]) & 3) || !t[HASH] || !t[SYMTAB] || !t[STRTAB]) return 0;
  const uint *hash = range(o, t[HASH], 8, 4);
  if (!hash || !hash[0] || hash[0] > MAX_SYM || !hash[1] || hash[1] > MAX_SYM ||
      !range(o, t[HASH], 4*(2+hash[0]+hash[1]), 4)) return 0;
  o->nsyms = hash[1];
  o->symbols = range(o, t[SYMTAB], 16*o->nsyms, 4);
  o->strings = range(o, t[STRTAB], t[STRSZ], 4);
  return o->symbols && o->strings && !o->strings[0] && !o->strings[t[STRSZ]-1];
}

static int load(struct object *o, const char *path, int main) {
  uint size = read_file(path);
  const struct elfhdr *h = (const void *)file;
  if (!size || h->magic != ELF_MAGIC || h->elf[0] != 1 || h->elf[1] != 1 ||
      h->elf[2] != 1 || h->type != 3 || h->machine != 3 || h->version != 1 ||
      h->ehsize != 52 || h->phentsize != 32 || !h->phnum || h->phnum > MAX_PH ||
      h->phoff < 52 || (h->phoff & 3) || h->phoff > size ||
      h->phnum*32u > size - h->phoff) return 0;
  o->count = h->phnum;
  const struct proghdr *dyn = 0, *interp = 0;
  uint end = 0, phdr_seen = 0;
  for (uint i = 0; i < o->count; ++i) {
    struct proghdr *p = &o->ph[i];
    // Avoid a compiler-generated REP MOVS on the compact CPU.
    for (uint j = 0; j < sizeof *p; ++j)
      ((volatile uchar *)p)[j] = file[h->phoff+i*sizeof *p+j];
    if (p->off > size || p->filesz > size - p->off) return 0;
    switch (p->type) {
    case ELF_PROG_LOAD: {
      uint mask = p->align - 1;
      if (p->vaddr < end || p->vaddr >= LIMIT || p->memsz > LIMIT - p->vaddr ||
          p->filesz > p->memsz || p->align > 4096 ||
          (p->align && ((mask & p->align) || ((p->vaddr ^ p->off) & mask))) ||
          (p->flags != 4 && p->flags != 5 && p->flags != 6)) return 0;
      end = p->vaddr + p->memsz;
      for (uint j = 0; j < p->filesz; ++j) o->data[p->vaddr+j] = file[p->off+j];
      break;
    }
    case PT_INTERP: if (!main || interp) return 0; interp = p; break;
    case PT_DYNAMIC: if (dyn) return 0; dyn = p; break;
    case PT_GNU_STACK: if (p->flags & 1) return 0; break;
    case PT_PHDR:
      if (phdr_seen || p->off != h->phoff || p->vaddr != h->phoff ||
          p->filesz != o->count*32 || p->memsz != p->filesz) return 0;
      phdr_seen = 1;
      break;
    case 0: case PT_GNU_RELRO: case PT_NOTE: break;
    default: return 0;
    }
  }
  if (!dyn) return 0;
  int mapped = 0;
  for (uint i = 0; i < o->count; ++i) {
    const struct proghdr *p = &o->ph[i];
    if (p->type != ELF_PROG_LOAD) continue;
    if (!p->off && !p->vaddr && p->filesz >= h->phoff + 32*o->count && p->flags == 4)
      o->phdr = PTR(o->data + h->phoff);
    if (dyn->off >= p->off && dyn->off - p->off <= p->filesz &&
        dyn->filesz <= p->filesz - (dyn->off - p->off) &&
        dyn->vaddr == p->vaddr + (dyn->off - p->off)) mapped = 1;
  }
  if (main) {
    static const char ld[] = "/lib/ld-linux.so.2";
    if (!interp || interp->filesz != sizeof ld || file[interp->off+sizeof ld-1] ||
        !same((const char *)file+interp->off, ld) || !o->phdr ||
        !range(o, h->entry, 1, 5)) return 0;
    o->entry = PTR(o->data + h->entry);
  }
  return mapped && (!phdr_seen || o->phdr) && tables(o, dyn, main);
}

// The SysV hash header supplies nchain. For these small tables a bounded
// linear lookup also lets us reject ambiguous definitions.
static uint resolve(struct object *o, uint index, uint kind) {
  if (o != &app || !index || index >= o->nsyms) return 0;
  const struct symbol *ref = &o->symbols[index];
  const char *name = name_at(o, ref->name);
  if (!name || ref->section || ref->other || (ref->info != 0x11 && ref->info != 0x12) ||
      (kind == R_JMP_SLOT && ref->info != 0x12)) return 0;
  uint addr = 0;
  for (uint i = 1; i < lib.nsyms; ++i) {
    const struct symbol *s = &lib.symbols[i];
    if (!same(name, name_at(&lib, s->name))) continue;
    if (addr || !s->section || s->section >= 0xff00 || s->other ||
        s->info != ref->info || s->size < ref->size) return 0;
    addr = PTR(range(&lib, s->value, s->size, s->info == 0x12 ? 5 : 0));
    if (!addr) return 0;
  }
  return addr;
}

static int relocate(struct object *o) {
  uint *t = o->tags, used[MAX_REL], count = 0;
  if (o->relcount > t[RELSZ] / 8) return 0;
  for (uint plt = 0; plt < 2; ++plt) {
    uint pos = t[plt ? JMPREL : REL], bytes = t[plt ? PLTRELSZ : RELSZ];
    if (!pos && !bytes) continue;
    if (!pos || !bytes || (pos & 3) || (bytes & 7) || bytes / 8 > MAX_REL - count ||
        (plt ? t[PLTREL] != REL : t[RELENT] != 8)) return 0;
    const struct pair *rels = range(o, pos, bytes, 4);
    if (!rels) return 0;
    for (uint i = 0; i < bytes / 8; ++i) {
      uint dst = rels[i].a, kind = rels[i].b & 255, sym = rels[i].b >> 8;
      uint *slot = range(o, dst, 4, 6);
      if (!slot || (dst & 3) || (dst < o->dyn_end && dst+4 > o->dynamic)) return 0;
      if (!plt && i < o->relcount && kind != R_RELATIVE) return 0;
      for (uint j = 0; j < count; ++j)
        if (used[j] == dst) return 0;
      used[count++] = dst;
      if (!plt && kind == R_RELATIVE && !sym) {
        if (!range(o, *slot, 1, 0)) return 0;
        *slot += PTR(o->data);
      } else {
        if (kind != (plt ? R_JMP_SLOT : R_GLOB_DAT)) return 0;
        uint addr = resolve(o, sym, kind);
        if (!addr) return 0;
        *slot = addr;
      }
    }
  }
  return 1;
}

static int dependency(const char *program) {
  const char *name = name_at(&app, app.tags[NEEDED]);
  if (!name || name[0] == '.') return 0;
  char path[128];
  uint dir = 0;
  for (uint i = 0; program[i]; ++i) {
    if (i >= sizeof path - 1) return 0;
    path[i] = program[i];
    if (program[i] == '/') dir = i+1;
  }
  for (uint i = 0; name[i]; ++i) {
    char c = name[i];
    if (dir >= sizeof path - 1 || !((c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z') ||
        (c >= '0' && c <= '9') || c == '.' || c == '_' || c == '-')) return 0;
    path[dir++] = c;
  }
  path[dir] = 0;
  return load(&lib, path, 0) && same(name, name_at(&lib, lib.tags[SONAME]));
}

int tool_main(int argc, char **argv) {
  if (argc < 2) return error("usage: ld-xos program [args]\n", 2);
  if (!load(&app, argv[1], 1)) return error("ld-xos: invalid PIE\n", 126);
  if (!dependency(argv[1])) return error("ld-xos: invalid dependency\n", 126);
  if (!relocate(&lib) || !relocate(&app)) return error("ld-xos: relocation failed\n", 126);

  // Keep the kernel's aligned stack, envp and strings. Drop our argv[0] and
  // rebind image-specific auxiliary entries. No rtld_fini hook in EDX.
  // Preserve the forward direction set on entry. Compact lacks CLD.
  uint *sp = (uint *)argv - 1;
  uint *src = sp + 2, *dst = sp + 1;
  *sp = argc - 1;
  while ((*dst++ = *src++)) {}
  while ((*dst++ = *src++)) {}
  for (;;) {
    uint key = *src++, val = *src++;
    if (key == 3) val = app.phdr;
    if (key == 5) val = app.count;
    if (key == 9) val = app.entry;
    if (key == 31) val = sp[1];
    *dst++ = key;
    *dst++ = val;
    if (!key) break;
  }
  __asm__ volatile("movl %0, %%esp\n"
                   "xorl %%edx, %%edx\n"
                   "xorl %%ebp, %%ebp\n"
                   "jmp *%%eax" : : "c"(sp), "a"(app.entry) : "memory");
  __builtin_unreachable();
}
