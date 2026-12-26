// SPDX-License-Identifier: GPL-3.0-only
// Single active application. No hardware isolation on this CPU.
#include "syscall.h"
#include "elf32.h"
#include "vfs.h"
#include "linux_fs.h"
#include "tn20.h"
#include "../apps/syscall.h"
#include <string.h>

static uint32_t heap_base, heap_end;
// A variable-index bit mask can compile to BT, absent on the compact core.
static uint8_t closed[3];
static char line[64];
static unsigned pos, used;

// Read by the assembly exit path. Every launch explicitly sets the ABI.
int linux_mode;
void syscall_begin(uint32_t end, int linux_abi) {
  linux_mode = linux_abi;
  if (linux_mode) linux_fd_begin();
  heap_base = heap_end = (end + 15u) & ~15u;
  memset(closed, 0, sizeof closed);
  pos = used = 0;
}

static int valid(uint32_t p, unsigned n) {
  if (!n) return 1;
  if (p < APP_BASE || p >= 0x7f0000u) return 0;
  if (p >= APP_LIMIT) return n <= 0x7f0000u - p;
  return p < heap_end && n <= heap_end - p;
}

static int input(char *buf, unsigned count) {
  if (pos == used) {
    pos = used = 0;
    tn20_puts("\036read> ");
    for (;;) {
      int c = tn20_getc();
      if (!used && c == 4) return 0;
      if (c == '\r' || c == '\n') break;
      if (used < sizeof line - 1) line[used++] = (char)c;
    }
    line[used++] = '\n';
  }
  if (count > used - pos) count = used - pos;
  memcpy(buf, line + pos, count);
  pos += count;
  return (int)count;
}

// exit is handled directly in the gate to abandon the entire application stack.
int syscall_dispatch(unsigned nr, uint32_t a, uint32_t b, uint32_t c,
                     uint32_t d, uint32_t e, uint32_t f) {
  (void)f;
  unsigned stat_bytes = sizeof(struct xos_stat);
  if (linux_mode) {
    switch (nr) {
      case 41: case 63: case 330: return linux_dup(a, b, c, nr);
      case 55: case 221: return linux_fcntl(a, b, c);
      case XOS_CLOSE: return linux_close(a);
      case XOS_LSEEK: return linux_seek(a, (int)b, c);
      case 140: { // _llseek: high, low, result pointer, whence
        if (linux_resolve(a) < 0) return -9;
        if (!valid(d, 8)) return -14;
        if (b != (c & 0x80000000u ? 0xffffffffu : 0)) return -75;
        int result = linux_seek(a, (int)c, e);
        if (result < 0) return result;
        uint32_t pair[2] = {(uint32_t)result, 0};
        memcpy((void *)d, pair, sizeof pair);
        return 0;
      }
      case XOS_STAT: case 107: case 195: case 196:
        stat_bytes = nr >= 195 ? 96 : 64;
        nr = XOS_STAT;
        break;
      case 108: case 197:
        if (linux_resolve(a) < 0) return -9;
        if (!valid(b, nr == 197 ? 96 : 64)) return -14;
        return linux_stat(NULL, a, (void *)b, nr == 197);
      case XOS_GETDENTS: case 220:
        if (linux_resolve(a) < 0) return -9;
        if (!valid(b, c)) return -14;
        return linux_dents(a, (void *)b, c, nr == 220);
      case XOS_READ: case XOS_WRITE: {
        int raw = linux_resolve(a);
        if (raw < 0) return raw;
        a = (unsigned)raw;
        break;
      }
      default: break;
    }
  }
  switch (nr) {
    case XOS_BRK:
      if (a >= heap_base && a <= APP_LIMIT) {
        if (a > heap_end) memset((void *)heap_end, 0, a - heap_end);
        heap_end = a;
      }
      return (int)heap_end;
    case XOS_LSEEK:
      if (a < 3) return closed[a] ? -9 : -29;
      return fs_lseek(a, (int)b, c);
    case XOS_GETDENTS:
      if (c < sizeof(struct xos_dirent)) return -22;
      if (!valid(b, sizeof(struct xos_dirent))) return -14;
      return fs_getdents(a, (struct xos_dirent *)b);
    case XOS_UNLINK:
    case XOS_MKDIR:
    case XOS_RMDIR:
    case XOS_STAT:
    case XOS_OPEN:
      if (nr == XOS_STAT && !valid(b, stat_bytes)) return -14;
      for (unsigned i = 0; i < 256; ++i) {
        if (!valid(a + i, 1)) return -14;
        if (!((const char *)a)[i]) {
          if (!i) return -2;
          if (linux_mode) {
            const char *path = (const char *)a;
            if (nr == XOS_STAT) return linux_stat(path, 0, (void *)b, stat_bytes == 96);
            if (nr == XOS_OPEN) return linux_open(path, b, c);
            if (nr == XOS_UNLINK && xos_ram_path(path))
              return ram_unlink(path[4] ? path + 4 : "/");
          }
          if (nr == XOS_STAT) return fs_stat((const char *)a, (struct xos_stat *)b);
          if (nr == XOS_MKDIR) return fs_mkdir((const char *)a);
          if (nr != XOS_OPEN) return fs_remove((const char *)a, nr == XOS_RMDIR);
          return fs_open((const char *)a, b);
        }
      }
      return -36;
    case XOS_CLOSE:
      if (a >= 3) return fs_close(a);
      if (closed[a]) return -9;
      closed[a] = 1;
      return 0;
    case XOS_WRITE:
    case XOS_READ:
      if (a < 3 && closed[a]) return -9;
      if (nr == XOS_WRITE && (!a || (a >= 3 && !fs_active(a)))) return -9;
      if (nr == XOS_READ && a && !fs_active(a)) return -9;
      if (!valid(b, c)) return -14;
      if (a >= 3 && nr == XOS_WRITE) return fs_write(a, (const void *)b, c);
      if (!c) return 0;
      if (nr == XOS_READ)
        return a ? fs_read(a, (void *)b, c) : input((char *)b, c);
      console_write((const char *)b, c);
      return (int)c;
    default: return -38;
  }
}
