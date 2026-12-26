// SPDX-License-Identifier: GPL-3.0-only
// Single active application. No hardware isolation on this CPU.
#include "syscall.h"
#include "elf32.h"
#include "fs.h"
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
  (void)d;
  (void)e;
  (void)f;
  // Do not write native records to Linux buffers. Linux ABI adapters are pending.
  if (linux_mode && (nr == XOS_STAT || nr == XOS_GETDENTS)) return -38;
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
      if (nr == XOS_STAT && !valid(b, sizeof(struct xos_stat))) return -14;
      for (unsigned i = 0; i < 256; ++i) {
        if (!valid(a + i, 1)) return -14;
        if (!((const char *)a)[i]) {
          if (!i) return -2;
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
