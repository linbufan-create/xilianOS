// SPDX-License-Identifier: GPL-3.0-only
// A fixed, non-creatable device namespace. Offsets belong to VFS descriptions.
#include "vfs.h"
#include "video.h"
#include "console.h"
#include <string.h>

struct device { const char *name; unsigned id, size; };
static struct device nodes[] = {
  {"", DEV_ROOT, 0}, {"fb0", DEV_FB, FB_SIZE}, {"console", DEV_CONSOLE, 0},
  {"null", DEV_NULL, 0}, {"zero", DEV_ZERO, 0}, {"full", DEV_FULL, 0}
};
#define NODE_COUNT (sizeof nodes / sizeof nodes[0])

static int present(unsigned id) {
  if (id == DEV_FB) return video_type() != VIDEO_NONE;
  if (id == DEV_CONSOLE) return video_type() == VIDEO_DIRECT;
  return 1;
}

static int lookup(const char *p) {
  while (*p == '/') ++p;
  for (unsigned i = 0; i < NODE_COUNT; ++i) {
    const char *s = p, *name = nodes[i].name;
    while (*name && *s == *name) { ++s; ++name; }
    if (*name || (*s && *s != '/')) continue;
    if (*s == '/') return -20;
    return present(nodes[i].id) ? (int)i : -19;
  }
  return -2;
}

unsigned dev_identity(const char *path, const struct file *f) {
  if (f) return ((struct device *)f->object)->id;
  int i = lookup(path + 4);
  return i < 0 ? 0 : nodes[i].id;
}

static int device_stat(const char *path, struct xos_stat *st) {
  int i = lookup(path);
  if (i < 0) return i;
  st->type = i ? XOS_DT_CHR : XOS_DT_DIR;
  st->size = nodes[i].size;
  return 0;
}

static int device_open(struct file *f, const char *path) {
  int i = lookup(path);
  if (i < 0) return i;
  if (f->flags == XOS_O_DIRECTORY) {
    if (i) return -20;
  } else {
    if (!i) return -21;
    if (nodes[i].id == DEV_FB || nodes[i].id == DEV_CONSOLE) {
      if (f->flags & ~3u) return -22;
    } else if (f->flags & XOS_O_EXCL) {
      return -17; // Redirection may open these nodes but never create them.
    }
    if (nodes[i].id == DEV_CONSOLE && f->flags != XOS_O_WRONLY) return -13;
  }
  f->object = nodes + i;
  return 0;
}
static int device_close(struct file *f) { (void)f; return 0; }
static unsigned device_size(struct file *f) { return ((struct device *)f->object)->size; }

static int device_next(struct file *f, struct xos_dirent *ent, struct listing *extra) {
  while (f->pos < NODE_COUNT - 1) {
    const struct device *node = nodes + ++f->pos;
    if (!present(node->id)) continue;
    ent->type = XOS_DT_CHR;
    const char *s = node->name;
    unsigned i = 0;
    while (*s) ent->name[i++] = *s++;
    ent->name[i] = 0;
    if (extra) {
      extra->inode = node->id;
      extra->size = node->size;
    }
    return 1;
  }
  return 0;
}

static int device_rewind(struct file *f) { f->pos = 0; return 0; }

int dev_seek(struct file *f, unsigned pos) {
  if (dev_identity(NULL, f) != DEV_FB) return -29;
  return pos <= FB_SIZE ? 0 : -22;
}

static int device_read(struct file *f, void *buf, unsigned count) {
  unsigned id = dev_identity(NULL, f);
  if (id == DEV_FB) return fb_read(f->pos, buf, count);
  if (id == DEV_NULL) return 0;
  if (id != DEV_ZERO && id != DEV_FULL) return -9;
  if (count > INT32_MAX) return -22;
  memset(buf, 0, count);
  return (int)count;
}

static int device_write(struct file *f, const void *buf, unsigned count) {
  unsigned id = dev_identity(NULL, f);
  if (id == DEV_FB) return fb_write(f->pos, buf, count);
  if (id == DEV_FULL) return -28;
  if (count > INT32_MAX) return -22;
  if (id == DEV_NULL || id == DEV_ZERO) return (int)count;
  if (id != DEV_CONSOLE) return -9;
  const unsigned char *p = buf;
  for (unsigned i = 0; i < count; ++i) screen_putc(p[i]);
  return (int)count;
}

const struct fs_ops dev_ops = {
  .stat = device_stat, .open = device_open, .close = device_close, .size = device_size,
  .next = device_next, .read = device_read, .write = device_write, .rewind = device_rewind
};
