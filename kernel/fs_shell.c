// SPDX-License-Identifier: GPL-3.0-only
// Shell and loader use the same descriptors and mount policy as applications.
#include "console.h"
#include "elf32.h"
#include "vfs.h"
#include "path.h"
#include <string.h>

static void number(uint32_t n) {
  char buf[10];
  unsigned i = 0;
  do {
    buf[i++] = '0' + n % 10;
    n /= 10;
  } while (n);
  while (i) con_putc(buf[--i]);
}

static void printable(unsigned c) {
  con_putc(c >= 32 && c < 127 ? (char)c : '?');
}

static int list(int fd) {
  struct xos_dirent ent;
  struct listing info;
  for (unsigned i = 0; ; ++i) {
    int rc = fs_next(fd, &ent, &info);
    if (rc <= 0) {
      if (!i && !rc) con_puts("(empty)\r\n");
      return rc;
    }
    if (i == 128) {
      con_puts("[listing limited to 128 entries]\r\n");
      return 0;
    }
    if (ent.type == XOS_DT_DIR) con_puts("<DIR>");
    else if (ent.type == XOS_DT_CHR) con_puts("<CHR>");
    else number(info.size);
    con_putc(' ');
    for (const char *p = ent.name; *p; ++p) printable((uint8_t)*p);
    if (info.alias[0]) {
      con_puts(" [");
      for (const char *p = info.alias; *p; ++p) printable((uint8_t)*p);
      con_putc(']');
    }
    con_puts("\r\n");
  }
}

static int cat(int fd) {
  uint8_t buf[512];
  int newline = 0, cr = 0;
  for (unsigned i = 0; i < 16; ++i) {
    int n = fs_read(fd, buf, sizeof buf);
    if (n < 0) return n;
    if (!n) break;
    for (int j = 0; j < n; ++j) {
      unsigned c = buf[j];
      newline = c == '\n' || c == '\r';
      if (newline) {
        if (!cr || c != '\n') con_puts("\r\n");
      } else if (c == '\t') con_putc('\t');
      else printable(c);
      cr = c == '\r';
    }
  }
  if (!newline) con_puts("\r\n");
  struct file *f = fs_file(fd);
  if (f->pos < f->ops->size(f)) con_puts("[truncated at 8192 bytes]\r\n");
  return 0;
}

static void report(int rc) {
  const char *s = "Filesystem read failed";
  switch (rc) {
    case 0: s = "OK"; break;
    case -2: s = "Not found"; break;
    case -13: s = "Access denied"; break;
    case -19: s = "Device unavailable"; break;
    case -16: s = "Busy"; break;
    case -17: s = "Already exists"; break;
    case -20: s = "Not a directory"; break;
    case -21: s = "Is a directory"; break;
    case -22: s = "Invalid path"; break;
    case -28: s = "No space left"; break;
    case -30: s = "Read-only filesystem"; break;
    case -36: s = "Name too long"; break;
    case -84: s = "SD commit uncertain. Check card before retry"; break;
    case -39: s = "Directory not empty"; break;
  }
  con_puts(s);
  con_puts("\r\n");
}

void fs_command(enum action op, const char *path) {
  if (op == PROBE) {
    fat_probe();
    return;
  }
  if (op == SHOW && !*path) {
    con_puts("Usage: cat PATH\r\n");
    return;
  }
  char resolved[XOS_PATH_MAX];
  int error = path_resolve(shell_cwd, *path ? path : ".", resolved);
  if (error) { report(error); return; }
  path = resolved;
  if (op == SHOW && xos_dev_path(path)) { report(-13); return; }
  int fd = fs_open(path, op == LIST ? XOS_O_DIRECTORY : 0);
  if (fd < 0) {
    report(fd);
    return;
  }
  fs_file(fd)->budget = 257;
  int rc = op == LIST ? list(fd) : cat(fd);
  fs_close(fd);
  if (rc) report(rc);
}

static int copy(const char *src, const char *dest) {
  if (xos_dev_path(src) || xos_dev_path(dest)) return -13;
  int in = fs_open(src, 0);
  if (in < 0) return in;
  int out = fs_open(dest, XOS_O_WRONLY | XOS_O_CREAT | XOS_O_EXCL);
  int rc = out;
  if (out >= 0) {
    uint8_t buf[1024];
    while ((rc = fs_read(in, buf, sizeof buf)) > 0) {
      int n = fs_write(out, buf, rc);
      if (n != rc) {
        rc = n < 0 ? n : -5;
        break;
      }
    }
    fs_close(out);
    if (rc) fs_remove(dest, 0);
  }
  fs_close(in);
  return rc;
}

static int text(const char *path, const char *s, int append) {
  unsigned n = 0;
  while (s[n]) ++n;
  int fd = fs_open(path, XOS_O_WRONLY | XOS_O_CREAT | (append ? XOS_O_APPEND : XOS_O_TRUNC));
  if (fd < 0) return fd;
  int rc = fs_write(fd, s, n);
  fs_close(fd);
  return rc < 0 ? rc : 0;
}

static int save(const char *path, const char *name) {
  if (!xos_ram_path(path)) return -22;
  uint8_t *buf = (uint8_t *)0x100000;
  int fd = fs_open(path, 0);
  if (fd < 0) return fd;
  struct file *f = fs_file(fd);
  unsigned size = f->ops->size(f);
  unsigned pos = 0;
  if (size <= 0x30010u) {
    while (pos < size) {
      int n = fs_read(fd, buf + pos, size - pos);
      if (n <= 0) break;
      pos += n;
    }
  }
  fs_close(fd);
  return pos == size ? fs_publish(name, buf, size) : -22;
}

static void change_dir(const char *name) {
  static char previous[XOS_PATH_MAX];
  char next[XOS_PATH_MAX];
  int swap = name[0] == '-' && !name[1];
  if (swap && !*previous) { con_puts("No previous directory\r\n"); return; }
  memcpy(next, shell_cwd, path_size(shell_cwd));
  int rc = path_cd(next, swap ? previous : *name ? name : "/ram");
  if (rc) { report(rc); return; }
  memcpy(previous, shell_cwd, path_size(shell_cwd));
  memcpy(shell_cwd, next, path_size(next));
  if (swap) { con_puts(shell_cwd); con_puts("\r\n"); }
  else report(0);
}

enum operation { MKDIR, RMDIR, REMOVE, WRITE, APPEND, COPY, SAVE, MOUNTS, CD, PWD };

static int mutate(unsigned op, char *name, char *rest) {
  char path[XOS_PATH_MAX], dest[XOS_PATH_MAX];
  int rc = path_resolve(shell_cwd, name, path);
  if (rc) return rc;
  switch (op) {
    case MKDIR: return fs_mkdir(path);
    case RMDIR: return path_rmdir(shell_cwd, name, path, 0);
    case REMOVE: return fs_remove(path, 0);
    case COPY:
      rc = path_resolve(shell_cwd, rest, dest);
      return rc ? rc : copy(path, dest);
    // Keep the card filename outside cwd resolution. This command creates a new file.
    case SAVE: return save(path, rest);
    default: return text(path, rest, op == APPEND);
  }
}

int fs_shell(char *line) {
  static const char *const words[] = {
    "mkdir", "rmdir", "rm", "write", "append", "cp", "save", "mounts", "cd", "pwd"
  };
  for (unsigned i = 0; i < sizeof words / sizeof *words; ++i) {
    char *p = line;
    const char *q = words[i];
    while (*q && *p == *q) { ++p; ++q; }
    if (*q || (*p && *p != ' ')) continue;
    while (*p == ' ') ++p;
#ifdef XOS_PC
    if (i == MOUNTS) con_puts("/ram RAMFS rw volatile\r\n/dev DEVFS devices\r\n");
#else
    if (i == MOUNTS) con_puts("/ram RAMFS rw volatile\r\n/sd FAT32 ro (also /)\r\n/dev DEVFS devices\r\n");
#endif
    else if (i == PWD) {
      if (*p) con_puts("Usage: pwd\r\n");
      else { con_puts(shell_cwd); con_puts("\r\n"); }
    } else if (i == CD) change_dir(p);
    else if (!*p) con_puts("Missing path\r\n");
    else if (i <= REMOVE) report(mutate(i, p, NULL));
    else {
      char *s = p;
      while (*s && *s != ' ') ++s;
      if (!*s || !s[1]) con_puts("Missing text or destination\r\n");
      else { *s++ = 0; report(mutate(i, p, s)); }
    }
    return 1;
  }
  return 0;
}

int fs_read_image(const char *path, const uint8_t **image, uint32_t *size) {
  char resolved[XOS_PATH_MAX];
  int rc = path_resolve(shell_cwd, path, resolved);
  if (rc) { report(rc); return 0; }
  path = resolved;
  if (xos_dev_path(path)) { report(-13); return 0; }
  int fd = fs_open(path, 0);
  if (fd < 0) {
    report(fd);
    return 0;
  }
  struct file *f = fs_file(fd);
  *size = f->ops->size(f);
  unsigned done = 0;
  uint8_t *buf = (uint8_t *)(uintptr_t)elf32_stage(*size);
  // Bound FAT traffic even with one FAT lookup per data sector.
  f->budget = 1 + 2 * ((*size >> 9) + !!(*size & 511));
  if (!buf) con_puts("ELF exceeds 3 MiB\r\n");
  else while (done < *size) {
    int n = fs_read(fd, buf + done, *size - done);
    if (n <= 0) {
      con_puts("ELF read failed\r\n");
      break;
    }
    done += n;
  }
  fs_close(fd);
  if (done != *size) return 0;
  *image = buf;
  return 1;
}
