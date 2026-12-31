// SPDX-License-Identifier: GPL-3.0-only
// Full Tang profile. Only copy named files, never pointers, free blocks,
// descriptor state, stale padding or the shell's XPM ownership markers.
#include "ramfs.c"
#include "xenv.h"

struct entry {
  uint32_t size;
  uint16_t mode;
  uint8_t parent, type;
  char name[64];
};
struct snapshot {
  uint32_t magic, crc, bytes, count;
  struct entry items[];
};
#define XEV1 0x31564558u
_Static_assert(sizeof(struct entry) == 72 && sizeof(struct snapshot) == 16, "XEV1 layout");
_Static_assert(sizeof(struct snapshot) + (NODES-1)*72 + CAPACITY <= XENV_LIMIT, "snapshot size");

static unsigned checksum(const uint8_t *data, unsigned size) {
  unsigned table[256];
  for (unsigned i = 0; i < 256; ++i) {
    unsigned c = i;
    for (unsigned b = 0; b < 8; ++b) c = (c >> 1) ^ ((c & 1) ? 0xedb88320u : 0);
    table[i] = c;
  }
  unsigned c = ~0u;
  for (unsigned i = 8; i < size; ++i) c = (c >> 8) ^ table[(c ^ data[i]) & 255];
  return ~c;
}

static int same(const char *a, const char *b) {
  while (*a && *a == *b) { ++a; ++b; }
  return *a == *b;
}

enum role { INVALID, ROOT, CC, LIB, CLIENT, CONFIG, BIN, DB, AUR, PACMAN, LOCAL,
            PACKAGE, CACHE, FILE_DATA };
static unsigned root_role(const char *name) {
  static const char *const names[] = {"xtcc", "xlib.o", "xaur", "pm.conf", "bin", "db", "aur"};
  for (unsigned i = CC; i <= AUR; ++i)
    if (same(name, names[i - CC])) return i;
  return INVALID;
}

static unsigned child_role(unsigned parent, const char *name) {
  switch (parent) {
    case ROOT: return root_role(name);
    case BIN: return same(name, "pacman") ? PACMAN : FILE_DATA;
    case DB: return same(name, "local") ? LOCAL : INVALID;
    case LOCAL: return PACKAGE;
    case PACKAGE: return same(name, "desc") || same(name, "files") ? FILE_DATA : INVALID;
    case AUR: return CACHE;
    case CACHE: return same(name, ".SRCINFO") || same(name, "src.tar.gz") ? FILE_DATA : INVALID;
    default: return INVALID;
  }
}

// Validate the entire graph before allocating anything. Parent IDs use a
// virtual root 0 and one-based record numbers, independent of RAMFS slots.
static int inspect(const struct snapshot *s) {
  // Index the role table directly. A set of comparisons can emit BT.
  enum { DIRECTORY = 1, NONEMPTY = 2, EXECUTABLE = 4 };
  static const volatile uint8_t flags[] = {
    [CC] = EXECUTABLE | NONEMPTY, [LIB] = NONEMPTY, [CLIENT] = EXECUTABLE | NONEMPTY,
    [CONFIG] = NONEMPTY, [BIN] = DIRECTORY, [DB] = DIRECTORY, [AUR] = DIRECTORY,
    [PACMAN] = EXECUTABLE | NONEMPTY, [LOCAL] = DIRECTORY, [PACKAGE] = DIRECTORY,
    [CACHE] = DIRECTORY, [FILE_DATA] = 0
  };
  uint8_t roles[NODES];
  roles[0] = ROOT;
  unsigned cursor = sizeof *s + s->count * sizeof(struct entry);
  unsigned required = 0, needed = 0, pairs = 0;
  int bootstrap = 0;
  if (cursor > s->bytes) return -22;
  for (unsigned i = 0; i < s->count; ++i) {
    const struct entry *e = s->items + i;
    const char *n = e->name;
    if (e->parent > i || e->mode > 0777 || !*n || n[63] || same(n, ".") || same(n, ".."))
      return -22;
    for (unsigned j = 0; n[j]; ++j)
      if (n[j] < 32 || n[j] > 126 || n[j] == '/' || n[j] == '\\') return -22;
    for (unsigned j = 0; j < i; ++j)
      if (s->items[j].parent == e->parent && same(n, s->items[j].name)) return -22;
    unsigned parent = roles[e->parent];
    unsigned kind = child_role(parent, n);
    if (!kind) return -22;
    roles[i + 1] = kind;
    if (kind <= LOCAL) ++required;
    // Each package/cache directory admits exactly two unique filenames.
    if (kind == PACKAGE || kind == CACHE) pairs += 2;
    if (parent == PACKAGE || parent == CACHE) {
      if (!e->size) return -22;
      --pairs;
    }
    if (kind == PACKAGE && same(n, "pacman-3.5.4-1")) bootstrap = 1;
    unsigned rule = flags[kind];
    int dir = rule & DIRECTORY;
    if (e->type != (dir ? XOS_DT_DIR : XOS_DT_REG) || (dir && e->size) ||
        e->size > s->bytes - cursor) return -22;
    if ((rule & EXECUTABLE) && !(e->mode & 0100)) return -22;
    if ((rule & NONEMPTY) && !e->size) return -22;
    needed += blocks(e->size);
    cursor += e->size;
  }
  if (!bootstrap || pairs || required != LOCAL - ROOT || cursor != s->bytes || needed > BLOCKS)
    return -22;
  return (int)needed;
}

int xenv_encode(uint8_t *data) {
  struct snapshot *s = (struct snapshot *)data;
  uint8_t queue[NODES];
  queue[0] = 0;
  unsigned count = 0;
  for (unsigned head = 0; head <= count; ++head) {
    for (unsigned i = 1; i < NODES; ++i) {
      struct node *p = nodes + i;
      if (!p->type || p->parent != queue[head] || p->installed ||
          (!head && !root_role(p->name))) continue;
      if (p->refs || count == NODES-1) return -16;
      struct entry *e = s->items + count;
      e->parent = head;
      e->type = p->type;
      e->mode = p->mode;
      e->size = p->size;
      memset(e->name, 0, sizeof e->name);
      for (unsigned j = 0; p->name[j]; ++j) e->name[j] = p->name[j];
      queue[++count] = i;
    }
  }
  s->magic = XEV1;
  s->count = count;
  unsigned cursor = sizeof *s + count * sizeof(struct entry);
  for (unsigned i = 1; i <= count; ++i) {
    struct file f = {.object = nodes + queue[i]};
    unsigned n = ram_size(&f);
    cursor += ram_read(&f, data + cursor, n);
  }
  s->bytes = cursor;
  if (inspect(s) < 0) return -22;
  s->crc = checksum(data, cursor);
  return cursor;
}

int xenv_decode(const uint8_t *data, unsigned size) {
  const struct snapshot *s = (const struct snapshot *)data;
  if (size < sizeof *s || size > XENV_LIMIT || s->magic != XEV1 || s->bytes != size ||
      s->count >= NODES || s->crc != checksum(data, size)) return -22;
  int needed = inspect(s);
  if (needed < 0) return needed;
  unsigned free = 0;
  uint8_t slots[NODES];
  slots[0] = 0;
  for (unsigned i = 1; i < NODES; ++i) {
    if (!nodes[i].type) slots[++free] = i;
    else if (!nodes[i].parent && root_role(nodes[i].name)) return -17;
  }
  if (free < s->count || (unsigned)needed > BLOCKS - allocated) return -28;
  const uint8_t *src = (const uint8_t *)(s->items + s->count);
  for (unsigned i = 1; i <= s->count; ++i) {
    const struct entry *e = s->items + i-1;
    struct node *p = nodes + slots[i];
    memset(p, 0, sizeof *p);
    p->parent = slots[e->parent];
    p->type = e->type;
    p->mode = e->mode;
    memcpy(p->name, e->name, sizeof p->name);
    struct file f = {.object = p};
    if (e->size && ram_write(&f, src, e->size) != (int)e->size) {
      while (i) {
        p = nodes + slots[i--];
        truncate_node(p);
        p->type = 0;
      }
      return -28;
    }
    src += e->size;
  }
  return 0;
}
