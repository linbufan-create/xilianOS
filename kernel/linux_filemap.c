// SPDX-License-Identifier: GPL-3.0-only
// Linux i386 private file mappings on a flat address space. Snapshot at
// map time. No file writeback, page faults or protection enforcement.
#include "linux_memory.h"
#include "linux_fs.h"
#include "vfs.h"
#include <string.h>

enum { PRIVATE = 2, ANONYMOUS = 0x20, DENYWRITE = 0x800, EXECUTABLE = 0x1000,
       READ = 1, WRITE = 2, EXEC = 4, PAGE = LINUX_PAGE_SIZE };

// The two obsolete advisory flags are still emitted by i386 loaders.
int linux_map(uint32_t heap, uint32_t hint, unsigned len, unsigned prot,
              unsigned flags, int fd, unsigned pgoff) {
  flags &= ~(DENYWRITE | EXECUTABLE);
  if (flags & ANONYMOUS) return linux_mmap2(heap, hint, len, prot, flags, fd, pgoff);
  if (!len || !(flags & 3) || (flags & 3) == 3) return -22;
  if ((flags & ~LINUX_MAP_FIXED_NOREPLACE) != PRIVATE || !(prot & READ) || (prot & ~(READ | WRITE | EXEC))) return -95;

  int raw = linux_resolve(fd);
  if (raw < 0) return raw;
  // Linux checks read permission even for descriptors without mmap.
  // F_GETFL also resolves the access mode of pipes and console aliases.
  if ((linux_fcntl(fd, 3, 0) & 3) == XOS_O_WRONLY) return -13;
  struct file *file = fs_file(raw);
  if (!file || file->ops == &dev_ops || file->flags == XOS_O_DIRECTORY) return -19;
  int exact = flags & LINUX_MAP_FIXED_NOREPLACE;
  if (len > APP_LIMIT - (exact ? APP_BASE : heap)) return -12;

  // Check in pages before converting to the VFS's 32-bit byte offsets.
  // A Linux access to a page wholly after EOF could raise SIGBUS. Refuse
  // such ranges up front. The last partial page keeps its zero-filled tail.
  unsigned size = file->ops->size(file);
  if (!size || pgoff > (size - 1) / PAGE) return -95;
  unsigned pos = pgoff * PAGE;
  unsigned span = (len + PAGE - 1) & ~(PAGE - 1);
  unsigned bytes = size - pos;
  if (span - PAGE >= bytes) return -95;
  if (bytes > span) bytes = span;

  // Reuse the shared page allocator and its fork reservation. Do not consume
  // a VFS slot, disturb a dup alias or expose an address after a short read.
  int addr = linux_map_pages(heap, hint, span, exact, 1);
  if (addr < 0) return addr;
  unsigned done = 0;
  while (done < bytes) {
    int n = fs_positioned(file, 0, (void *)(addr + done), bytes - done, pos + done);
    if (n <= 0) {
      linux_munmap(heap, addr, span);
      return n ? n : -5;
    }
    done += n;
  }
  return addr;
}

// The original i386 mmap carries one pointer to six words and a byte
// offset. mmap2 carries the last argument in EBP, in units of 4096 bytes.
int linux_old_mmap(uint32_t heap, uint32_t args) {
  uint32_t a[6];
  if (!linux_buffer_valid(heap, args, sizeof a)) return -14;
  memcpy(a, (void *)args, sizeof a);
  if (a[5] & (PAGE - 1)) return -22;
  return linux_map(heap, a[0], a[1], a[2], a[3], (int)a[4], a[5] / PAGE);
}
