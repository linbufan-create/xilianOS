// SPDX-License-Identifier: GPL-3.0-only
// Fixed mount table. Unprefixed paths, including "/", keep the original SD root.
#include "vfs.h"
#include <string.h>

static struct file files[4];

static const struct fs_ops *route(const char **path) {
  const char *p = *path;
  if (xos_dev_path(p)) {
    *path = p + 4;
    return &dev_ops;
  }
  if (xos_ram_path(p)) {
    *path = p[4] ? p + 4 : "/";
    return &ram_ops;
  }
  if (p[0] == '/' && p[1] == 's' && p[2] == 'd' && (!p[3] || p[3] == '/'))
    *path = p[3] ? p + 3 : "/";
  return &fat_ops;
}

struct file *fs_file(unsigned fd) {
  return fd >= 3 && fd < 7 && files[fd - 3].ops ? &files[fd - 3] : NULL;
}

int fs_active(unsigned fd) { return fs_file(fd) != NULL; }

int fs_stat(const char *path, struct xos_stat *st) {
  const struct fs_ops *ops = route(&path);
  return ops->stat(path, st);
}

int fs_mkdir(const char *path) {
  const struct fs_ops *ops = route(&path);
  return ops->mkdir ? ops->mkdir(path) : -30;
}

int fs_remove(const char *path, int directory) {
  const struct fs_ops *ops = route(&path);
  return ops->remove ? ops->remove(path, directory) : -30;
}

int fs_rename(const char *from, const char *to) {
  const struct fs_ops *ops = route(&from);
  if (ops != route(&to)) return -18; // EXDEV
  return ops == &ram_ops ? ram_rename(from, to) : -30;
}

int fs_open(const char *path, unsigned flags) {
  const struct fs_ops *ops = route(&path);
  if (flags != XOS_O_DIRECTORY) {
    if (flags && !ops->write) return -30;
    if ((flags & ~(3u | XOS_O_CREAT | XOS_O_EXCL | XOS_O_TRUNC | XOS_O_APPEND)) ||
        (flags & 3) == 3 || ((flags & XOS_O_EXCL) && !(flags & XOS_O_CREAT)) ||
        ((flags & (XOS_O_TRUNC | XOS_O_APPEND)) && !(flags & 3))) return -22;
  }
  unsigned slot = 0;
  while (slot < 4 && files[slot].ops) ++slot;
  if (slot == 4) return -24;
  struct file *f = files + slot;
  f->flags = flags;
  f->slot = slot;
  f->pos = f->budget = 0;
  int rc = ops->open(f, path);
  if (rc) return rc;
  f->ops = ops;
  return slot + 3;
}

int fs_next(unsigned fd, struct xos_dirent *ent, struct listing *extra) {
  struct file *f = fs_file(fd);
  if (!f) return -9;
  if (f->flags != XOS_O_DIRECTORY) return -20;
  memset(ent, 0, sizeof *ent);
  if (extra) {
    extra->alias[0] = 0;
    extra->inode = 0;
  }
  return f->ops->next(f, ent, extra);
}

int fs_getdents(unsigned fd, struct xos_dirent *ent) {
  return fs_next(fd, ent, NULL);
}

int fs_lseek(unsigned fd, int offset, unsigned whence) {
  struct file *f = fs_file(fd);
  if (!f) return -9;
  if (f->flags == XOS_O_DIRECTORY) return -29;
  // Linux drivers/char/mem.c null_lseek ignores offsets for all valid origins.
  if (dev_stream(f)) return whence <= 4 ? 0 : -22;
  if (whence > 2) return -22;
  unsigned start = whence == 0 ? 0 : whence == 1 ? f->pos : f->ops->size(f);
  if (offset < 0 && 0u - (unsigned)offset > start) return -22;
  unsigned next = start + (unsigned)offset;
  if ((offset > 0 && next < start) || next > INT32_MAX) return -75;
  if (f->ops == &dev_ops) {
    int rc = dev_seek(f, next);
    if (rc) return rc;
  }
  f->pos = next;
  return (int)next;
}

static int read_file(struct file *f, void *buf, unsigned n) {
  if (!f || (f->flags & 3) == XOS_O_WRONLY) return -9;
  if (f->flags == XOS_O_DIRECTORY) return -21;
  if (!n) return 0;
  if (dev_stream(f)) return f->ops->read(f, buf, n);
  unsigned size = f->ops->size(f);
  if (f->pos >= size) return 0;
  if (n > size - f->pos) n = size - f->pos;
  if (f->ops != &dev_ops && n > 4096) n = 4096;
  int rc = f->ops->read(f, buf, n);
  if (rc > 0) f->pos += rc;
  return rc;
}

static int write_file(struct file *f, const void *buf, unsigned n) {
  if (!f || !(f->flags & 3) || !f->ops->write) return -9;
  // Even a zero-byte write to /dev/full returns ENOSPC.
  if (dev_stream(f)) return f->ops->write(f, buf, n);
  if (!n) return 0;
  unsigned old = f->pos;
  if (high_flag(f, XOS_O_APPEND)) f->pos = f->ops->size(f);
  int rc = f->ops->write(f, buf, n);
  if (rc > 0 && (f->ops != &dev_ops || dev_identity(NULL, f) != DEV_CONSOLE))
    f->pos += rc;
  else f->pos = old;
  return rc;
}

int fs_read(unsigned fd, void *buf, unsigned n) {
  return read_file(fs_file(fd), buf, n);
}

int fs_write(unsigned fd, const void *buf, unsigned n) {
  return write_file(fs_file(fd), buf, n);
}

// Position is private to this call, even while the backend is running.
// Keep the original object and any cumulative sector-read budget. FatFs
// already repositions its FIL on the next read when the offsets differ.
int fs_positioned(struct file *f, int write, void *buf, unsigned n, unsigned pos) {
  struct file at;
  memcpy(&at, f, sizeof at);
  at.pos = pos;
  int rc = write ? write_file(&at, buf, n) : read_file(&at, buf, n);
  f->budget = at.budget;
  return rc;
}

int fs_close(unsigned fd) {
  struct file *f = fs_file(fd);
  if (!f) return -9;
  int rc = f->ops->close(f);
  f->ops = NULL;
  return rc;
}

void fs_cleanup(void) {
  for (unsigned fd = 3; fd < 7; ++fd)
    if (fs_active(fd)) fs_close(fd);
}
