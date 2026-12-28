// SPDX-License-Identifier: GPL-3.0-only
// One open description per descriptor. Only the VFS updates file offsets.
#ifndef XOS_VFS_H
#define XOS_VFS_H
#include "fs.h"

struct file {
  const struct fs_ops *ops;
  void *object;
  unsigned flags, pos, slot;
  unsigned budget;
};

// Inspect the high flag byte directly. Clang otherwise emits BT, which the
// little-endian compact CPU cannot execute.
static inline int high_flag(const struct file *f, unsigned mask) {
  return ((const volatile unsigned char *)&f->flags)[1] & (mask >> 8);
}

struct listing {
  uint32_t size, inode;
  char alias[16];
};

struct fs_ops {
  int (*stat)(const char *, struct xos_stat *);
  int (*open)(struct file *, const char *);
  int (*close)(struct file *);
  unsigned (*size)(struct file *);
  int (*next)(struct file *, struct xos_dirent *, struct listing *);
  int (*read)(struct file *, void *, unsigned);
  int (*write)(struct file *, const void *, unsigned);
  int (*mkdir)(const char *);
  int (*remove)(const char *, int);
  int (*rewind)(struct file *);
};

extern const struct fs_ops fat_ops, ram_ops, dev_ops;
enum { DEV_ROOT = 1, DEV_FB, DEV_CONSOLE };
unsigned dev_identity(const char *path, const struct file *f);
int dev_seek(struct file *f, unsigned pos);
// RAM node identity and lifetime for Linux status and unlink semantics.
int ram_identity(const char *path, struct file *file, unsigned *mode, unsigned *links);
unsigned ram_used_kib(void);
unsigned ram_parent(struct file *file);
void ram_set_mode(struct file *file, unsigned mode);
int ram_chmod(const char *path, struct file *file, unsigned mode);
int ram_mkdir_mode(const char *path, unsigned mode);
int ram_unlink(const char *path);
int ram_rename(const char *from, const char *to);
void ram_mark_installed(struct file *file);
int ram_installed(const char *path);
#define XOS_PACMAN_PATH "/ram/bin/pacman"
int ram_executable(const char *path);
void fat_probe(void);
struct file *fs_file(unsigned fd);
int fs_positioned(struct file *f, int write, void *buf, unsigned n, unsigned pos);
int fs_next(unsigned fd, struct xos_dirent *ent, struct listing *extra);
#endif
