// SPDX-License-Identifier: GPL-3.0-only
// Use the Linux i386 ABI, not the fixed-size native XOS filesystem records.
#include <dirent.h>
#include <errno.h>
#include <fcntl.h>
#include <stddef.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>
#include "../../libc/internal.h"

#ifndef XOS_INT80
#error "The pacman port requires Linux i386 system calls"
#endif

enum { SYS_ACCESS = 33, SYS_STAT64 = 195, SYS_LSTAT64 = 196, SYS_FSTAT64 = 197, SYS_GETDENTS64 = 220 };
_Static_assert(sizeof(struct stat) == 96 && offsetof(struct stat, st_mode) == 16 &&
               offsetof(struct stat, st_nlink) == 20 && offsetof(struct stat, st_size) == 44 &&
               offsetof(struct stat, st_ino) == 88, "i386 stat64 layout");
_Static_assert(offsetof(struct dirent, d_reclen) == 16 &&
               offsetof(struct dirent, d_name) == 19, "i386 getdents64 layout");

// These upstream parsers have fixed line buffers. A missing final newline
// is allowed. Embedded NULs and oversized records must not split a directive.
char *pm_readline(char *line, int capacity, FILE *stream) {
  if (ferror(stream)) return NULL;
  int n = 0;
  for (;;) {
    int c = fgetc(stream);
    if (c == EOF) {
      if (!n || ferror(stream)) return NULL;
      break;
    }
    if (!c || n >= capacity - 1) {
      stream->error = 1;
      errno = c ? EOVERFLOW : EINVAL;
      return NULL;
    }
    line[n++] = (char)c;
    if (c == '\n') break;
  }
  line[n] = 0;
  return line;
}

static int result(int rc) {
  if (rc >= 0) return rc;
  errno = -rc;
  return -1;
}

int stat(const char *path, struct stat *st) {
  return result(xos_call(NULL, SYS_STAT64, (uintptr_t)path, (uintptr_t)st, 0));
}
int lstat(const char *path, struct stat *st) {
  return result(xos_call(NULL, SYS_LSTAT64, (uintptr_t)path, (uintptr_t)st, 0));
}
int fstat(int fd, struct stat *st) {
  return result(xos_call(NULL, SYS_FSTAT64, fd, (uintptr_t)st, 0));
}

int access(const char *path, int mode) {
  if (mode & ~(R_OK | W_OK | X_OK)) return result(-EINVAL);
  int rc = xos_call(NULL, SYS_ACCESS, (uintptr_t)path, mode, 0);
  // Pre-access kernels support only an existence check via stat64.
  // Never turn EACCES, EROFS or an unsupported mode into success.
  if (rc != -ENOSYS || mode != F_OK) return result(rc);
  struct stat st;
  return stat(path, &st);
}

// XilianOS has no symlinks. Check the original path before folding components
// so that /ram/missing/../file cannot evade a failed directory lookup.
char *realpath(const char *path, char *out) {
  struct stat st;
  if (!path || *path != '/') {
    errno = path && !*path ? ENOENT : EINVAL;
    return NULL;
  }
  if (stat(path, &st) < 0) return NULL;
  size_t size = strlen(path) + 1;
  if (size > PATH_MAX) { errno = ENAMETOOLONG; return NULL; }
  if (!out && !(out = malloc(size))) return NULL;
  size_t n = 1;
  out[0] = '/';
  while (*path) {
    while (*path == '/') ++path;
    const char *part = path;
    while (*path && *path != '/') ++path;
    size_t len = path - part;
    if (!len || (len == 1 && part[0] == '.')) continue;
    if (len == 2 && part[0] == '.' && part[1] == '.') {
      while (n > 1 && out[n-1] != '/') --n;
      if (n > 1) --n;
    } else {
      if (n > 1) out[n++] = '/';
      memmove(out + n, part, len);
      n += len;
    }
  }
  out[n] = 0;
  return out;
}

struct pm_directory {
  int fd;
  unsigned pos, used;
  struct dirent entry;
  unsigned char data[512];
};

DIR *opendir(const char *path) {
  int fd = open(path, O_RDONLY | O_DIRECTORY | O_LARGEFILE | O_CLOEXEC);
  if (fd < 0) return NULL;
  DIR *dir = malloc(sizeof *dir);
  if (!dir) {
    close(fd);
    errno = ENOMEM;
    return NULL;
  }
  dir->fd = fd;
  dir->pos = dir->used = 0;
  return dir;
}

int dirfd(DIR *dir) { return dir ? dir->fd : result(-EBADF); }

void rewinddir(DIR *dir) {
  if (!dir) { errno = EBADF; return; }
  if (lseek(dir->fd, 0, SEEK_SET) == 0) dir->pos = dir->used = 0;
}

struct dirent *readdir(DIR *dir) {
  if (!dir) { errno = EBADF; return NULL; }
  if (dir->pos == dir->used) {
    int n = result(xos_call(NULL, SYS_GETDENTS64, dir->fd,
                            (uintptr_t)dir->data, sizeof dir->data));
    if (n <= 0) return NULL;
    if ((unsigned)n > sizeof dir->data) goto malformed;
    dir->pos = 0;
    dir->used = n;
  }
  // One syscall may fill the buffer with several variable-length records.
  const unsigned char *p = dir->data + dir->pos;
  unsigned left = dir->used - dir->pos;
  if (left < 24) goto malformed;
  unsigned len = p[16] | (p[17] << 8);
  if (len > left || len < 24 || (len & 7)) goto malformed;
  unsigned end = offsetof(struct dirent, d_name);
  while (end < len && p[end]) ++end;
  if (end == len || end - offsetof(struct dirent, d_name) >= sizeof dir->entry.d_name)
    goto malformed;
  memcpy(&dir->entry, p, end + 1);
  dir->pos += len;
  return &dir->entry;
malformed:
  errno = EIO;
  return NULL;
}

int closedir(DIR *dir) {
  if (!dir) return result(-EBADF);
  int rc = close(dir->fd);
  free(dir);
  return rc;
}
