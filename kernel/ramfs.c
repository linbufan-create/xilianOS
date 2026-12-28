// SPDX-License-Identifier: GPL-3.0-only
// Volatile data occupies the gap between ELF staging and the application arena.
// Metadata lives in kernel BSS. Never expose bytes left over from another file.
#include "vfs.h"
#include "elf32.h"
#include <string.h>

#define BLOCK 4096u
#define BASE (FILE_BASE + ELF_STAGE_BYTES)
#define CAPACITY (APP_BASE - BASE)
#define BLOCKS (CAPACITY / BLOCK)
#define NODES 64
#define GROUP_SIZE 16u
// Each non-root node, including an unlinked open file, has at most one
// partial group. Full groups together cannot exceed BLOCKS / GROUP_SIZE.
#define GROUPS (NODES - 1 + BLOCKS / GROUP_SIZE)
_Static_assert(BLOCKS <= 256 && BLOCKS * BLOCK == CAPACITY, "RAM block indices");
_Static_assert(GROUPS <= 256, "RAM block group indices");
// On a PC, the original low-memory range crosses the VGA/firmware hole.
#if defined(XOS_HOST_TEST) || defined(XOS_PC)
static uint8_t pool[CAPACITY];
#else
#define pool ((uint8_t *)BASE)
#endif

struct node {
  unsigned parent, type, refs, size, mode;
  unsigned installed;
  char name[64];
#ifdef XOS_RAMFS_DIRECT
  uint8_t map[BLOCKS];
#else
  uint8_t groups[(BLOCKS + GROUP_SIZE - 1) / GROUP_SIZE];
#endif
};
static struct node nodes[NODES];
#ifndef XOS_RAMFS_DIRECT
static uint8_t block_map[GROUPS][GROUP_SIZE];
static uint8_t group_used[GROUPS];
#endif
static uint8_t used[BLOCKS];
static unsigned allocated;

unsigned ram_used_kib(void) { return allocated * (BLOCK / 1024); }

struct destination {
  const char *name;
  unsigned parent, len;
};

// Only the last component can be created. A rename destination uses the
// same checks but returns its location without allocating a temporary node.
static int walk(const char *path, unsigned create, int exclusive, struct destination *dest) {
  unsigned parent = 0;
  nodes[0].type = XOS_DT_DIR;
  nodes[0].mode = 0755;
  while (*path == '/') ++path;
  if (!*path) return dest ? -21 : exclusive ? -17 : 0;
  for (;;) {
    const char *name = path;
    while (*path && *path != '/') {
      if (*path < 32 || *path > 126 || *path == '\\') return -22;
      ++path;
    }
    unsigned len = path - name;
    if (len >= sizeof nodes[0].name) return -36;
    if (name[0] == '.' && (len == 1 || (len == 2 && name[1] == '.'))) return -22;
    int slash = *path == '/';
    while (*path == '/') ++path;
    unsigned i, empty = 0;
    for (i = 1; i < NODES; ++i) {
      struct node *p = nodes + i;
      if (!p->type) empty = i;
      else if (p->parent == parent && !memcmp(name, p->name, len) && !p->name[len]) break;
    }
    if (dest && !*path) {
      if (i != NODES && nodes[i].type == XOS_DT_DIR) return -21;
      if (slash) return -20;
      dest->parent = parent;
      dest->name = name;
      dest->len = len;
      return i == NODES ? 0 : (int)i;
    }
    if (i == NODES) {
      if (*path || !create) return -2;
      if (slash && create != XOS_DT_DIR) return -20;
      if (!empty) return -28;
      struct node *p = nodes + empty;
      p->installed = 0;
      p->parent = parent;
      p->type = create;
      p->mode = create == XOS_DT_DIR ? 0755 : 0644;
      memcpy(p->name, name, len);
      p->name[len] = 0;
      return empty;
    }
    if (slash && nodes[i].type != XOS_DT_DIR) return -20;
    if (!*path) return exclusive ? -17 : (int)i;
    parent = i;
  }
}

static int lookup(const char *path, unsigned create, int exclusive) {
  return walk(path, create, exclusive, NULL);
}

static unsigned blocks(unsigned n) { return (n + BLOCK - 1) / BLOCK; }

static uint8_t *block_entry(struct node *p, unsigned i) {
#ifdef XOS_RAMFS_DIRECT
  return &p->map[i];
#else
  return &block_map[p->groups[i / GROUP_SIZE]][i % GROUP_SIZE];
#endif
}

static void truncate_node(struct node *p) {
  unsigned count = blocks(p->size);
  for (unsigned i = 0; i < count; ++i) used[*block_entry(p, i)] = 0;
#ifndef XOS_RAMFS_DIRECT
  for (unsigned i = 0; i < count; i += GROUP_SIZE) group_used[p->groups[i / GROUP_SIZE]] = 0;
#endif
  allocated -= count;
  p->size = p->installed = 0;
}

static int ram_stat(const char *path, struct xos_stat *st) {
  int i = lookup(path, 0, 0);
  if (i < 0) return i;
  st->type = nodes[i].type;
  st->size = nodes[i].size;
  return 0;
}

int ram_mkdir_mode(const char *path, unsigned mode) {
  int i = lookup(path, XOS_DT_DIR, 1);
  if (i < 0) return i;
  nodes[i].mode = mode & 0777;
  return 0;
}

static int ram_mkdir(const char *path) {
  return ram_mkdir_mode(path, 0755);
}

static int ram_remove(const char *path, int directory) {
  int i = lookup(path, 0, 0);
  if (i < 0) return i;
  struct node *p = nodes + i;
  if (directory && p->type != XOS_DT_DIR) return -20;
  if (!i || p->refs) return -16;
  if (directory) {
    for (unsigned j = 1; j < NODES; ++j)
      if (nodes[j].type && nodes[j].parent == (unsigned)i) return -39;
  } else if (p->type == XOS_DT_DIR) return -21;
  truncate_node(p);
  p->type = 0;
  return 0;
}

static int ram_open(struct file *f, const char *path) {
  int i = lookup(path, f->flags & XOS_O_CREAT ? XOS_DT_REG : 0, f->flags & XOS_O_EXCL);
  if (i < 0) return i;
  struct node *p = nodes + i;
  if (f->flags == XOS_O_DIRECTORY) {
    if (p->type != XOS_DT_DIR) return -20;
    f->pos = 1;
  } else if (p->type == XOS_DT_DIR) return -21;
  if (high_flag(f, XOS_O_TRUNC)) truncate_node(p);
  f->object = p;
  ++p->refs;
  return 0;
}

// Linux unlink and rename detach an open file until the last independent
// open description is closed. Native remove retains EBUSY.
static void detach(struct node *p) {
  if (p->refs) p->parent = NODES;
  else {
    truncate_node(p);
    p->type = 0;
  }
}

int ram_unlink(const char *path) {
  int i = lookup(path, 0, 0);
  if (i < 0) return i;
  if (nodes[i].type == XOS_DT_DIR) return -21;
  detach(nodes + i);
  return 0;
}

int ram_rename(const char *from, const char *to) {
  int src = lookup(from, 0, 0);
  if (src < 0) return src;
  struct node *p = nodes + src;
  if (p->type != XOS_DT_REG) return -95; // No directory moves or cwd changes.
  struct destination dest;
  int dst = walk(to, 0, 0, &dest);
  if (dst < 0) return dst;
  if (dst == src) return 0;

  // The kernel runs a single foreground task. No allocation, I/O or
  // fallible operation remains after this point. Keep the source inode.
  if (dst) detach(nodes + dst);
  p->parent = dest.parent;
  memcpy(p->name, dest.name, dest.len + 1);
  p->installed = 0; // XPM verified its original path, not this new name.
  return 0;
}

int ram_identity(const char *path, struct file *file, unsigned *mode, unsigned *links) {
  int i = file ? (int)((struct node *)file->object - nodes) : lookup(path, 0, 0);
  if (i < 0) return i;
  *mode = nodes[i].mode;
  *links = nodes[i].parent == NODES ? 0 : 1;
  return i + 1;
}

unsigned ram_parent(struct file *file) {
  return ((struct node *)file->object)->parent + 1;
}

// Resolve by object for fchmod: an unlinked file can still have aliases
// after another file has taken its original name. The mount root and
// XPM's verified installation markers have fixed permissions.
int ram_chmod(const char *path, struct file *file, unsigned mode) {
  int i = file ? (int)((struct node *)file->object - nodes) : lookup(path, 0, 0);
  if (i < 0) return i;
  if (!i || nodes[i].installed) return -1;
  nodes[i].mode = mode & 0777;
  return 0;
}

void ram_set_mode(struct file *file, unsigned mode) {
  ((struct node *)file->object)->mode = mode & 0777;
}

// Only the trusted shell can mark a file after installation and readback.
void ram_mark_installed(struct file *f) {
  struct node *p = f->object;
  p->installed = 1;
  p->mode = 0755;
}

// Shell and desktop share the same lookup. ELF validation still happens on launch.
int ram_executable(const char *path) {
  if (!xos_ram_path(path)) return 0;
  int i = lookup(path+4, 0, 0);
  return i > 0 && nodes[i].type == XOS_DT_REG && (nodes[i].mode & 0100);
}

int ram_installed(const char *path) {
  if (!xos_ram_path(path)) return 0;
  int i = lookup(path+4, 0, 0);
  return i > 0 && nodes[i].installed;
}

static int ram_rewind(struct file *f) {
  f->pos = 1;
  return 0;
}

static int ram_close(struct file *f) {
  struct node *p = f->object;
  if (!--p->refs && p->parent == NODES) {
    truncate_node(p);
    p->type = 0;
  }
  return 0;
}

static unsigned ram_size(struct file *f) { return ((struct node *)f->object)->size; }

static int ram_next(struct file *f, struct xos_dirent *ent, struct listing *extra) {
  while (f->pos < NODES) {
    struct node *p = nodes + f->pos++;
    if (!p->type || nodes + p->parent != f->object) continue;
    ent->type = p->type;
    for (unsigned i = 0; p->name[i]; ++i) ent->name[i] = p->name[i];
    if (extra) {
      extra->size = p->size;
      extra->inode = f->pos;
    }
    return sizeof *ent;
  }
  return 0;
}

static uint8_t *address(struct node *p, unsigned pos) {
  return pool + BLOCK * *block_entry(p, pos / BLOCK) + pos % BLOCK;
}

static unsigned chunk(unsigned pos, unsigned left) {
  unsigned n = BLOCK - pos % BLOCK;
  return n < left ? n : left;
}

static int ram_read(struct file *f, void *buf, unsigned n) {
  for (unsigned i = 0; i < n;) {
    unsigned k = chunk(f->pos + i, n - i);
    memcpy((uint8_t *)buf + i, address(f->object, f->pos + i), k);
    i += k;
  }
  return n;
}

static int ram_write(struct file *f, const void *buf, unsigned n) {
  struct node *p = f->object;
  if (f->pos > CAPACITY || n > CAPACITY - f->pos) return -28;
  unsigned end = f->pos + n;
  // Preflight the entire allocation. ENOSPC leaves data and cursor untouched.
  if (blocks(end) > BLOCKS - allocated + blocks(p->size)) return -28;
  // The group bound guarantees an index for every preflighted data block.
  unsigned b = 0;
#ifndef XOS_RAMFS_DIRECT
  unsigned group = 0;
#endif
  for (unsigned i = blocks(p->size); i < blocks(end); ++i) {
#ifndef XOS_RAMFS_DIRECT
    if (!(i % GROUP_SIZE)) {
      while (group_used[group]) ++group;
      group_used[group] = 1;
      p->groups[i / GROUP_SIZE] = group++;
    }
#endif
    while (used[b]) ++b;
    used[b] = 1;
    ++allocated;
    *block_entry(p, i) = b++;
  }
  for (unsigned i = p->size; i < f->pos;) {
    unsigned k = chunk(i, f->pos - i);
    memset(address(p, i), 0, k);
    i += k;
  }
  for (unsigned i = 0; i < n;) {
    unsigned k = chunk(f->pos + i, n - i);
    memcpy(address(p, f->pos + i), (const uint8_t *)buf + i, k);
    i += k;
  }
  // Any successful write drops the package manager's ownership, even
  // when the new data is the same size or was written using a Linux fd.
  p->installed = 0;
  if (end > p->size) p->size = end;
  return n;
}

const struct fs_ops ram_ops = {
  ram_stat, ram_open, ram_close, ram_size, ram_next, ram_read, ram_write,
  ram_mkdir, ram_remove, ram_rewind
};
