// SPDX-License-Identifier: GPL-3.0-only
// Linux i386 wire layouts. Keep native VFS records and the four hardware-backed
// VFS slots separate from per-process descriptor numbers and descriptor flags.
#include "linux_fs.h"
#include "linux_poll.h"
#include "linux_abi.h"
#include "path.h"
#include "vfs.h"
#include <string.h>

enum { FD_COUNT = LINUX_FD_COUNT, O_LARGEFILE = 0x8000, O_CLOEXEC = 0x80000 };
struct descriptor { int raw; unsigned cloexec; };
struct description {
  unsigned flags, ino, parent, cookie, high_water;
  int ready;
  struct xos_dirent pending;
  unsigned child;
};
static struct descriptor fds[FD_COUNT];
static struct description open_files[7];
static unsigned creation_mask;
#ifndef XOS_NO_FORK
// A suspended task keeps its references to the same open descriptions.
// Share offsets, status flags and directory cookies, but not FD_CLOEXEC.
static struct descriptor saved_fds[FD_COUNT];
static unsigned saved_mask;
static int saved_active;

// Both tasks share the same bounded FIFO.
// All aliases of an endpoint share its status, including across fork.
enum { NONBLOCK = 0x800 };
static struct {
  uint8_t data[LINUX_PIPE_SIZE];
  unsigned head, count, serial, flags[2];
  int open[2];
} fifo;
_Static_assert((LINUX_PIPE_SIZE & (LINUX_PIPE_SIZE - 1)) == 0, "FIFO wrap");
#endif
// One canonical directory path per VFS slot, shared by all dup aliases.
// RAMFS cannot move directories or unlink an open directory. The other
// mounts are read-only, so the path remains valid until the last close.
static char directory_paths[4][XOS_PATH_MAX];

void linux_fd_begin(void) {
  // Each Linux launch starts with the shell default. A previous guest
  // may leave a restrictive mask even on an abnormal exit.
  creation_mask = 0022;
#ifndef XOS_NO_FORK
  saved_active = 0;
  fifo.open[0] = fifo.open[1] = 0;
#endif
  memset(open_files, 0, sizeof open_files);
  for (int i = 0; i < FD_COUNT; ++i)
    fds[i] = (struct descriptor){i < 3 ? i : -1, 0};
  open_files[1].flags = open_files[2].flags = XOS_O_WRONLY;
}

// Linux v6.12 kernel/sys.c, sys_umask. Only one guest can run at once.
int linux_umask(unsigned mask) {
  unsigned previous = creation_mask;
  creation_mask = mask & 0777;
  return previous;
}

int linux_resolve(unsigned fd) {
  return fd < FD_COUNT && fds[fd].raw >= 0 ? fds[fd].raw : -9;
}

static int directory_base(unsigned dirfd, const char **base) {
  int raw = linux_resolve(dirfd);
  if (raw < 0) return raw;
  struct file *f = fs_file(raw);
  if (!f || f->flags != XOS_O_DIRECTORY) return -20;
  *base = directory_paths[f->slot];
  return 0;
}

int linux_path_base(unsigned dirfd, const char *name, const char *cwd, const char **base) {
  if (*name == '/' || dirfd == LINUX_AT_FDCWD) {
    *base = cwd; // path_resolve starts absolute paths at the root.
    return 0;
  }
  return directory_base(dirfd, base);
}

int linux_fchdir(unsigned fd, char *cwd) {
  // fchdir requires a real descriptor, even for AT_FDCWD. Keep our
  // own copy so closing the last alias can safely release the slot.
  const char *base;
  int rc = directory_base(fd, &base);
  if (rc) return rc;
  unsigned n = 0;
  while (base[n]) ++n;
  memcpy(cwd, base, n + 1);
  return 0;
}

static int free_fd(unsigned first) {
  for (unsigned i = first; i < FD_COUNT; ++i)
    if (fds[i].raw < 0) return (int)i;
  return -24;
}

#ifndef XOS_NO_FORK
int linux_pipe(void *pair, unsigned flags) {
  if (flags & ~(O_CLOEXEC | NONBLOCK)) return -22;
  int rd = free_fd(0);
  if (rd < 0) return rd;
  int wr = free_fd(rd + 1);
  if (wr < 0) return wr;
  if (fifo.open[0] || fifo.open[1]) return -23; // ENFILE
  fifo.head = fifo.count = 0;
  if (!++fifo.serial) ++fifo.serial;
  fifo.open[0] = fifo.open[1] = 1;
  fifo.flags[0] = flags & NONBLOCK;
  fifo.flags[1] = fifo.flags[0] | XOS_O_WRONLY;
  unsigned close = (flags & O_CLOEXEC) != 0;
  fds[rd] = (struct descriptor){LINUX_PIPE_R, close};
  fds[wr] = (struct descriptor){LINUX_PIPE_W, close};
  int result[2] = {rd, wr};
  memcpy(pair, result, sizeof result);
  return 0;
}

int linux_pipe_bytes(void) { return (int)fifo.count; }

unsigned linux_pipe_events(void) {
  unsigned events = fifo.count ? LP_READ : 0;
  if (fifo.count < LINUX_PIPE_SIZE) events |= LP_WRITE;
  if (!fifo.open[0]) events |= LP_ERR;
  if (!fifo.open[1]) events |= LP_HUP;
  return events;
}

int linux_pipe_nonblock(unsigned raw) {
  return linux_pipe_end(raw) && (fifo.flags[raw - LINUX_PIPE_R] & NONBLOCK);
}

// Check the whole writev before touching the ring. The dispatcher can
// hand off a stalled blocking request before any byte has moved.
int linux_pipe_check(unsigned raw, int write, unsigned len) {
  if (raw != (unsigned)(write ? LINUX_PIPE_W : LINUX_PIPE_R)) return -9;
  if (!len) return 0;
  if (!write) return fifo.count || !fifo.open[1] ? 0 : -11;
  if (!fifo.open[0]) return -32;
  unsigned space = LINUX_PIPE_SIZE - fifo.count;
  if (!space || (len <= LINUX_PIPE_SIZE && len > space)) return -11;
  return 0;
}

int linux_pipe_io(unsigned raw, int write, void *buf, unsigned len) {
  int rc = linux_pipe_check(raw, write, len);
  if (rc) return rc;
  unsigned available = write ? LINUX_PIPE_SIZE - fifo.count : fifo.count;
  if (len > available) len = available;
  unsigned at = (fifo.head + (write ? fifo.count : 0)) & (LINUX_PIPE_SIZE - 1);
  unsigned first = LINUX_PIPE_SIZE - at;
  if (first > len) first = len;
  if (!len) return 0;
  uint8_t *bytes = buf;
  if (write) {
    memcpy(fifo.data + at, bytes, first);
    memcpy(fifo.data, bytes + first, len - first);
    fifo.count += len;
  } else {
    memcpy(bytes, fifo.data + at, first);
    memcpy(bytes + first, fifo.data, len - first);
    fifo.head = (fifo.head + len) & (LINUX_PIPE_SIZE - 1);
    fifo.count -= len;
  }
  return (int)len;
}
#endif

int linux_close(unsigned fd) {
  int raw = linux_resolve(fd);
  if (raw < 0) return raw;
  fds[fd].raw = -1;
  if (raw < 3) return 0;
  for (unsigned i = 0; i < FD_COUNT; ++i)
    if (fds[i].raw == raw) return 0;
#ifndef XOS_NO_FORK
  if (saved_active)
    for (unsigned i = 0; i < FD_COUNT; ++i)
      if (saved_fds[i].raw == raw) return 0;
  if (linux_pipe_end(raw)) {
    fifo.open[raw - LINUX_PIPE_R] = 0;
    return 0;
  }
#endif
  return fs_close(raw);
}

#ifndef XOS_NO_FORK
void linux_fds_fork(void) {
  memcpy(saved_fds, fds, sizeof fds);
  saved_mask = creation_mask;
  saved_active = 1;
}

void linux_fds_switch(void) {
  struct descriptor tmp[FD_COUNT];
  unsigned mask = saved_mask;
  memcpy(tmp, saved_fds, sizeof tmp);
  linux_fds_fork();
  memcpy(fds, tmp, sizeof tmp);
  creation_mask = mask;
}

void linux_fds_resume(void) {
  // Close the child table while parent references still pin their VFS slots.
  for (unsigned i = 0; i < FD_COUNT; ++i)
    if (fds[i].raw >= 0) linux_close(i);
  memcpy(fds, saved_fds, sizeof fds);
  creation_mask = saved_mask;
  saved_active = 0;
}
#endif

// Commit only after exec succeeds. Aliases share offsets and directory
// cookies, but each descriptor has its own close-on-exec bit.
void linux_fs_exec(void) {
  for (unsigned i = 0; i < FD_COUNT; ++i)
    if (fds[i].raw >= 0 && fds[i].cloexec) linux_close(i);
}

static int copy_fd(int raw, unsigned dst, unsigned cloexec) {
  if (fds[dst].raw >= 0) linux_close(dst);
  fds[dst] = (struct descriptor){raw, cloexec};
  return (int)dst;
}

int linux_dup(unsigned oldfd, unsigned newfd, unsigned flags, unsigned nr) {
  if (nr == 330 && (oldfd == newfd || (flags & ~O_CLOEXEC))) return -22;
  int raw = linux_resolve(oldfd);
  if (raw < 0) return raw;
  if (nr == 41) {
    int dst = free_fd(0);
    return dst < 0 ? dst : copy_fd(raw, dst, 0);
  }
  if (newfd >= FD_COUNT) return -9;
  if (oldfd == newfd) return (int)newfd;
  return copy_fd(raw, newfd, nr == 330 && flags != 0);
}

int linux_fcntl(unsigned fd, unsigned cmd, unsigned arg) {
  int raw = linux_resolve(fd);
  if (raw < 0) return raw;
#ifndef XOS_NO_FORK
  if (linux_pipe_end(raw)) {
    unsigned *status = fifo.flags + (raw - LINUX_PIPE_R);
    if (cmd == 1032) return LINUX_PIPE_SIZE; // F_GETPIPE_SZ
    if (cmd == 3) return (int)*status;
    if (cmd == 4) {
      unsigned allowed = NONBLOCK | XOS_O_APPEND;
      if (arg & ~(allowed | 3u | O_LARGEFILE)) return -22;
      *status = (*status & 3) | (arg & allowed);
      return 0;
    }
  }
#endif
  switch (cmd) {
    case 0: case 1030: { // F_DUPFD, F_DUPFD_CLOEXEC
      if (arg >= FD_COUNT) return -22;
      int dst = free_fd(arg);
      return dst < 0 ? dst : copy_fd(raw, dst, cmd == 1030);
    }
    case 1: return fds[fd].cloexec;
    case 2: fds[fd].cloexec = arg & 1; return 0;
    case 3: return (int)open_files[raw].flags;
    case 4: {
      struct description *o = open_files + raw;
      if (arg & ~(3u | O_LARGEFILE | XOS_O_DIRECTORY | XOS_O_APPEND)) return -22;
      unsigned append = arg & XOS_O_APPEND;
      struct file *f = fs_file(raw);
      if (append && f && f->ops == &dev_ops && !dev_stream(f)) return -22;
      o->flags = (o->flags & ~XOS_O_APPEND) | append;
      if (f && f->flags != XOS_O_DIRECTORY) {
        f->flags = (f->flags & ~XOS_O_APPEND) | append;
      }
      return 0;
    }
    default: return -22;
  }
}

// The FAT backend has no POSIX inode numbers. Fold ASCII case, mount aliases
// and repeated slashes consistently for path lookup and directory enumeration.
static unsigned fat_id(unsigned parent, const char *name) {
  unsigned hash = parent;
  while (*name && *name != '/') {
    unsigned char ch = *name++;
    if (ch >= 'a' && ch <= 'z') ch -= 32;
    hash = hash * 33u + ch;
  }
  return (hash * 33u + '/') | 1u;
}

static unsigned fat_path(const char *path, unsigned *parent) {
  if (path[0] == '/' && path[1] == 's' && path[2] == 'd' && (!path[3] || path[3] == '/'))
    path += 3;
  unsigned ino = 1;
  *parent = 1;
  while (*path) {
    if (*path == '/') { ++path; continue; }
    *parent = ino;
    ino = fat_id(ino, path);
    while (*path && *path != '/') ++path;
  }
  return ino;
}

static const char *ram_path(const char *path) { return path[4] ? path + 4 : "/"; }

int linux_chmod(const char *path, unsigned fd, unsigned mode) {
  if (path) {
    if (xos_ram_path(path)) return ram_chmod(ram_path(path), NULL, mode);
    struct xos_stat st;
    int rc = fs_stat(path, &st);
    if (rc) return rc;
    return xos_dev_path(path) ? -1 : -30;
  }
  int raw = linux_resolve(fd);
  if (raw < 0) return raw;
  if (raw < 3 || linux_pipe_end(raw)) return -1;
  struct file *f = fs_file(raw);
  if (!f) return -9;
  if (f->ops != &ram_ops) return f->ops == &dev_ops ? -1 : -30;
  return ram_chmod(NULL, f, mode);
}

int linux_mkdir(const char *path, unsigned mode) {
  if (!xos_ram_path(path)) return fs_mkdir(path);
  return ram_mkdir_mode(ram_path(path), mode & ~creation_mask);
}

int linux_open(const char *path, unsigned flags, unsigned mode) {
  int fd = free_fd(0);
  if (fd < 0) return fd;
  unsigned access = flags & ~(O_LARGEFILE | O_CLOEXEC);
  if (access & ~(3u | XOS_O_CREAT | XOS_O_EXCL | XOS_O_TRUNC |
                 XOS_O_DIRECTORY | XOS_O_APPEND)) return -22;
  if ((access & 3) == 3) return -22;
  // Test the high flag byte directly to avoid BT on the compact core.
  if ((((volatile uint8_t *)&access)[2] & 1) && (access & 3)) return -21;
  if (!(access & XOS_O_CREAT)) access &= ~XOS_O_EXCL;
  int ram = xos_ram_path(path);
  struct xos_stat st;
  int create = ram && (access & XOS_O_CREAT) && fs_stat(path, &st) == -2;
  int raw = fs_open(path, access);
  if (raw == -21 && !access) raw = fs_open(path, XOS_O_DIRECTORY);
  if (raw < 0) return raw;
  struct file *f = fs_file(raw);
  if (f->flags == XOS_O_DIRECTORY) {
    // The syscall layer resolved this path, including the final slash
    // required for the initial type check. Bases have no trailing slash.
    unsigned n = 0;
    while (n < XOS_PATH_MAX && path[n]) ++n;
    if (n == XOS_PATH_MAX) {
      fs_close(raw);
      return -36;
    }
    while (n > 1 && path[n-1] == '/') --n;
    memcpy(directory_paths[f->slot], path, n);
    directory_paths[f->slot][n] = 0;
  }
  struct description *o = open_files + raw;
  memset(o, 0, sizeof *o);
  o->flags = flags & (3u | XOS_O_APPEND | XOS_O_DIRECTORY | O_LARGEFILE);
  if (ram) {
    if (create) ram_set_mode(f, mode & ~creation_mask);
    unsigned perm, links;
    o->ino = ram_identity(NULL, f, &perm, &links);
    o->parent = ram_parent(f);
  } else if (f->ops == &dev_ops) {
    o->ino = dev_identity(NULL, f);
    o->parent = DEV_ROOT;
  } else {
    o->ino = fat_path(path, &o->parent);
  }
  return copy_fd(raw, fd, (flags & O_CLOEXEC) != 0);
}

// All wire fields are little endian. Byte stores also support unaligned buffers.
static void put16(uint8_t *p, unsigned v) { p[0] = v; p[1] = v >> 8; }
static void put32(uint8_t *p, unsigned v) { put16(p, v); put16(p + 2, v >> 16); }

enum { LINUX_FAT_DEV = 2 };
struct file_info { unsigned dev, ino, links, mode, size, rdev; };

// Resolve the same object and synthetic permissions for stat and access.
// No new VFS slot is required, even when the descriptor table is full.
static int file_info(const char *path, unsigned fd, struct file_info *out) {
  unsigned dev, ino, links = 1, mode, size = 0, perm = 0, rdev = 0;
  int raw = path ? -1 : linux_resolve(fd);
  if (!path && raw < 0) return raw;
#ifndef XOS_NO_FORK
  if (linux_pipe_end(raw)) {
    dev = 5;
    ino = fifo.serial;
    mode = 0010600;
  } else
#endif
  if (!path && raw < 3) {
    dev = 3;
    ino = 1;
    mode = 0020600;
    rdev = 0x440;
  } else {
    struct file *f = path ? NULL : fs_file(raw);
    struct xos_stat st;
    int ram;
    if (path) {
      int rc = fs_stat(path, &st);
      if (rc) return rc;
      ram = xos_ram_path(path);
    } else {
      ram = f->ops == &ram_ops;
      st.type = f->flags == XOS_O_DIRECTORY ? XOS_DT_DIR : XOS_DT_REG;
      st.size = st.type == XOS_DT_DIR ? 0 : f->ops->size(f);
    }
    int dir = st.type == XOS_DT_DIR;
    size = dir ? 0 : st.size;
    dev = ram ? 1 : LINUX_FAT_DEV;
    int device = path ? xos_dev_path(path) : f->ops == &dev_ops;
    if (device) {
      dev = 4;
      ino = dev_identity(path, f);
      switch (ino) {
        case DEV_FB: rdev = 0x1d00; break;
        case DEV_CONSOLE: rdev = 0x501; break;
        case DEV_NULL: rdev = 0x103; break;
        case DEV_ZERO: rdev = 0x105; break;
        case DEV_FULL: rdev = 0x107; break;
      }
      perm = dir ? 0555 : ino == DEV_CONSOLE ? 0222 : 0666;
    } else if (ram) {
      int id = ram_identity(path ? ram_path(path) : NULL, f, &perm, &links);
      if (id < 0) return id;
      ino = id;
    } else {
      unsigned parent;
      ino = path ? fat_path(path, &parent) : open_files[raw].ino;
      perm = dir ? 0555 : 0444;
    }
    mode = (dir ? 0040000u : device ? 0020000u : 0100000u) | perm;
  }
  out->dev = dev;
  out->ino = ino;
  out->links = links;
  out->mode = mode;
  out->size = size;
  out->rdev = rdev;
  return 0;
}

int linux_access(const char *path, unsigned fd, unsigned mode) {
  if (mode & ~7u) return -22;
  struct file_info s;
  int rc = file_info(path, fd, &s);
  if (rc) return rc;
  if (s.dev == LINUX_FAT_DEV && (mode & 2)) return -30;
  // All objects share LINUX_ID. Check owner bits, not open flags or
  // group/other bits. This is an advisory query, not a security boundary.
  return ((s.mode >> 6) & mode) == mode ? 0 : -13;
}

// Linux arch/x86/include/uapi/asm/stat.h, __i386__ layouts. The target
// has no RTC. Times and unused padding remain zero in both formats.
int linux_stat(const char *path, unsigned fd, void *buf, int wide) {
  struct file_info s;
  int rc = file_info(path, fd, &s);
  if (rc) return rc;
  if (!wide && s.size > INT32_MAX) return -75;
  unsigned blocks = (s.size >> 9) + ((s.size & 511) != 0);
  uint8_t *p = buf;
  memset(p, 0, wide ? 96 : 64);
  put32(p, s.dev);
  if (wide) {
    put32(p + 12, s.ino);
    put32(p + 16, s.mode);
    put32(p + 20, s.links);
    put32(p + 24, LINUX_ID);
    put32(p + 28, LINUX_ID);
    put32(p + 32, s.rdev);
    put32(p + 44, s.size);
    put32(p + 52, 4096);
    put32(p + 56, blocks);
    put32(p + 88, s.ino);
  } else {
    put32(p + 4, s.ino);
    put16(p + 8, s.mode);
    put16(p + 10, s.links);
    put16(p + 12, LINUX_ID);
    put16(p + 14, LINUX_ID);
    put32(p + 16, s.rdev);
    put32(p + 20, s.size);
    put32(p + 24, 4096);
    put32(p + 28, blocks);
  }
  return 0;
}

// One pending entry per open description. The backend can advance ahead of
// the visible cookie only while holding this entry for a short-buffer retry.
static int peek(int raw, struct description *o) {
  if (o->ready) return 1;
  if (o->cookie < 2) {
    o->pending.type = XOS_DT_DIR;
    o->pending.name[0] = '.';
    o->pending.name[1] = o->cookie ? '.' : 0;
    o->pending.name[2] = 0;
    o->child = o->cookie ? o->parent : o->ino;
  } else {
    struct listing extra;
    int rc = fs_next(raw, &o->pending, &extra);
    if (rc <= 0) return rc;
    o->child = extra.inode ? extra.inode : fat_id(o->ino, o->pending.name);
  }
  o->ready = 1;
  return 1;
}

static void advance(struct description *o) {
  o->ready = 0;
  if (++o->cookie > o->high_water) o->high_water = o->cookie;
}

// Linux v6.12 fs/read_write.c, ksys_pread64 and ksys_pwrite64.
// A NULL buffer here denotes a failed guest range check, except at size 0.
int linux_positioned(unsigned fd, int write, void *buf, unsigned n, unsigned lo, unsigned hi) {
  if (hi > INT32_MAX) return -22;
  int raw = linux_resolve(fd);
  if (raw < 0) return raw;
  if (raw < 3 || linux_pipe_end(raw)) return -29;
  struct file *f = fs_file(raw);
  if (!f) return -9;
  if (f->ops == &dev_ops && dev_identity(NULL, f) == DEV_CONSOLE) return -29;
  if (write ? !(f->flags & 3) : (f->flags & 3) == XOS_O_WRONLY) return -9;
  if (f->flags == XOS_O_DIRECTORY) return -21;
  if (n && !buf) return -14;
  if (hi == INT32_MAX && n > UINT32_MAX - lo) return -22;
  // No backend can hold more than UINT32_MAX bytes. Saturate, never wrap:
  // reads past EOF return 0, large writes fail for space, and Linux
  // O_APPEND still selects EOF inside write_file even for pwrite64.
  return fs_positioned(f, write, buf, n, hi ? UINT32_MAX : lo);
}

int linux_seek(unsigned fd, int offset, unsigned whence) {
  int raw = linux_resolve(fd);
  if (raw < 0) return raw;
  if (raw < 3 || linux_pipe_end(raw)) return -29;
  struct file *f = fs_file(raw);
  if (f->flags != XOS_O_DIRECTORY) return fs_lseek(raw, offset, whence);
  struct description *o = open_files + raw;
  if (whence == 1 && !offset) return (int)o->cookie;
  if (whence || (unsigned)offset > o->high_water) return -22;
  if ((unsigned)offset < o->cookie) {
    int rc = f->ops->rewind(f);
    if (rc) return rc;
    o->ready = 0;
    o->cookie = 0;
  }
  while (o->cookie < (unsigned)offset) {
    int rc = peek(raw, o);
    if (rc <= 0) return rc ? rc : -22;
    advance(o);
  }
  return offset;
}

int linux_dents(unsigned fd, void *buf, unsigned count, int wide) {
  int raw = linux_resolve(fd);
  if (raw < 0) return raw;
  if (raw < 3 || linux_pipe_end(raw) || fs_file(raw)->flags != XOS_O_DIRECTORY) return -20;
  struct description *o = open_files + raw;
  unsigned used = 0;
  while (used < count || !used) {
    int rc = peek(raw, o);
    if (rc <= 0) return used ? (int)used : rc;
    unsigned n = 0;
    while (o->pending.name[n]) ++n;
    unsigned len = wide ? (n + 20 + 7) & ~7u : (n + 12 + 3) & ~3u;
    if (len > count - used) return used ? (int)used : -22;
    uint8_t *p = (uint8_t *)buf + used;
    memset(p, 0, len);
    put32(p, o->child);
    put32(p + (wide ? 8 : 4), o->cookie + 1);
    put16(p + (wide ? 16 : 8), len);
    p[wide ? 18 : len - 1] = o->pending.type;
    memcpy(p + (wide ? 19 : 10), o->pending.name, n);
    advance(o);
    used += len;
  }
  return (int)used;
}
