// SPDX-License-Identifier: GPL-3.0-only
// Use the production VFS and RAMFS with ordinary host memory in place of SDRAM.
#include "../kernel/vfs.h"
#include <assert.h>
#include <stdio.h>
#include <string.h>

const struct fs_ops fat_ops = {0};
enum { CAP = 640 * 1024, PAGE = 4096 };
#define CREATE (XOS_O_CREAT | XOS_O_RDWR)

// With 63 nonempty files, each additional group needs 16 more blocks.
// Six 17-block files, one 2-block file and 56 singletons fill all 160
// blocks while attaining the maximum of 69 simultaneously live groups.
static unsigned pages(unsigned id) {
  return id < 6 ? 17 : id == 6 ? 2 : 1;
}

static void fragmented(void) {
  char path[32];
  unsigned char data[PAGE+2], expected[PAGE];
  assert(!ram_used_kib());
  for (unsigned page = 0; page < 17; ++page) {
    // Interleave allocations so consecutive logical pages are not neighbors.
    for (unsigned id = 0; id < 63; ++id) {
      if (page >= pages(id)) continue;
      snprintf(path, sizeof path, "/ram/f%u", id);
      int fd = fs_open(path, CREATE);
      assert(fd == 3 && fs_lseek(fd, 0, 2) == (int)page * PAGE);
      memset(data, 1 + id + page * 7, PAGE);
      assert(fs_write(fd, data, PAGE) == PAGE && !fs_close(fd));
    }
  }
  assert(ram_used_kib() == CAP / 1024);
  // One free block cannot satisfy a two-block extension. Even the portion
  // inside the last existing page must stay unchanged on ENOSPC.
  assert(!fs_remove("/ram/f62", 0));
  int fd = fs_open("/ram/f0", XOS_O_RDWR);
  assert(fd == 3 && fs_lseek(fd, -1, 2) == 17 * PAGE - 1);
  memset(data, 0xff, sizeof data);
  assert(fs_write(fd, data, sizeof data) == -28);
  assert(fs_lseek(fd, 0, 1) == 17 * PAGE - 1 && !fs_close(fd));
  assert(ram_used_kib() == (CAP - PAGE) / 1024);
  fd = fs_open("/ram/f62", CREATE);
  memset(data, 63, PAGE);
  assert(fd == 3 && fs_write(fd, data, PAGE) == PAGE && !fs_close(fd));
  assert(ram_used_kib() == CAP / 1024);

  for (unsigned id = 0; id < 63; ++id) {
    snprintf(path, sizeof path, "/ram/f%u", id);
    fd = fs_open(path, 0);
    assert(fd == 3 && fs_lseek(fd, 0, 2) == (int)pages(id) * PAGE);
    for (unsigned page = pages(id); page-- > 0;) {
      assert(fs_lseek(fd, page * PAGE, 0) == (int)page * PAGE);
      memset(expected, 1 + id + page * 7, PAGE);
      assert(fs_read(fd, data, PAGE) == PAGE && !memcmp(data, expected, PAGE));
    }
    if (pages(id) == 17) {
      assert(fs_lseek(fd, 16 * PAGE - 1, 0) == 16 * PAGE - 1);
      assert(fs_read(fd, data, 2) == 2);
      assert(data[0] == 1 + id + 15 * 7 && data[1] == 1 + id + 16 * 7);
    }
    assert(!fs_close(fd));
    if (!(id % 2)) assert(!fs_remove(path, 0));
  }

  // Reuse noncontiguous data blocks and group indices in one sparse write.
  int bytes = CAP - (int)ram_used_kib() * 1024;
  fd = fs_open("/ram/reuse", CREATE);
  assert(fd == 3 && fs_lseek(fd, bytes - 1, 0) == bytes - 1);
  assert(fs_write(fd, "Z", 1) == 1 && ram_used_kib() == CAP / 1024);
  assert(!fs_lseek(fd, 0, 0));
  memset(expected, 0, PAGE);
  for (int end = PAGE; end <= bytes; end += PAGE) {
    if (end == bytes) expected[PAGE-1] = 'Z';
    assert(fs_read(fd, data, PAGE) == PAGE && !memcmp(data, expected, PAGE));
  }
  assert(!ram_unlink("/reuse") && ram_used_kib() == CAP / 1024 && !fs_close(fd));
  for (unsigned id = 1; id < 63; id += 2) {
    snprintf(path, sizeof path, "/ram/f%u", id);
    fd = fs_open(path, 0);
    assert(fd == 3 && fs_lseek(fd, -1, 2) == (int)pages(id) * PAGE - 1);
    assert(fs_read(fd, data, 1) == 1 && data[0] == 1 + id + (pages(id) - 1) * 7);
    assert(!fs_close(fd) && !fs_remove(path, 0));
  }
  assert(!ram_used_kib());
}

int main(void) {
  // Even a single leaked group per round would exhaust the spare entries.
  for (int i = 0; i < 6; ++i) fragmented();
  puts("XILIANOS RAMFS FRAGMENTATION PASS");
  char buf[PAGE + 1];
  memset(buf, 'M', sizeof buf);
  struct xos_stat st;
  assert(fs_mkdir("/ram") == -17);
  assert(fs_remove("/ram", 1) == -16);
  assert(fs_mkdir("/ram/abc/nested") == -2);
  assert(!fs_mkdir("/ram/abc"));
  assert(!fs_mkdir("/ram/abc/nested"));
  assert(fs_open("/ram/abc/nested/.", CREATE) == -22);
  assert(fs_open("/ram/abc/nested/../x", CREATE) == -22);
  int a = fs_open("/ram/abc/nested/a", CREATE);
  int b = fs_open("/ram/abc/b", CREATE);
  assert(a == 3 && b == 4);
  assert(fs_write(a, buf, PAGE) == PAGE);
  assert(fs_write(b, "B", 1) == 1);
  assert(fs_lseek(a, CAP - PAGE - 1, 0) == CAP - PAGE - 1);
  assert(fs_write(a, "Z", 1) == 1);
  assert(fs_lseek(b, PAGE - 1, 0) == PAGE - 1);
  assert(fs_write(b, "XX", 2) == -28);
  assert(fs_lseek(b, 0, 1) == PAGE - 1);
  assert(!fs_stat("/ram/abc/b", &st) && st.size == 1);
  // Even a completely full block pool can move a live file across directories.
  assert(ram_used_kib() == CAP / 1024);
  ram_mark_installed(fs_file(b));
  assert(!fs_rename("/ram/abc/b", "/ram/abc//b") && ram_installed("/ram/abc/b"));
  assert(!fs_rename("/ram/abc/b", "/ram/abc/nested/longer"));
  assert(fs_stat("/ram/abc/b", &st) == -2);
  assert(ram_executable("/ram/abc/nested/longer") && !ram_installed("/ram/abc/nested/longer"));
  assert(!fs_rename("/ram/abc/nested/longer", "/ram/abc/b"));
  assert(fs_lseek(b, 0, 1) == PAGE - 1 && ram_used_kib() == CAP / 1024);
  assert(fs_lseek(b, 0, 0) == 0 && fs_read(b, buf, 1) == 1 && buf[0] == 'B');
  assert(fs_lseek(a, PAGE - 1, 0) == PAGE - 1);
  assert(fs_read(a, buf, sizeof buf) == PAGE && buf[0] == 'M');
  for (int i = 1; i < PAGE; ++i) assert(buf[i] == 0);
  assert(fs_lseek(a, -1, 2) == CAP - PAGE - 1 && fs_read(a, buf, 1) == 1 && buf[0] == 'Z');
  assert(!fs_close(a) && !fs_remove("/ram/abc/nested/a", 0));
  assert(fs_lseek(b, CAP - 1, 0) == CAP - 1);
  assert(fs_write(b, "Y", 1) == 1 && fs_write(b, "!", 1) == -28);
  assert(fs_lseek(b, -2, 2) == CAP - 2 && fs_read(b, buf, 2) == 2);
  assert(!buf[0] && buf[1] == 'Y');
  int c = fs_open("/ram/abc/b", XOS_O_TRUNC | XOS_O_WRONLY);
  assert(c == 3 && fs_lseek(b, 0, 2) == 0);
  assert(fs_read(c, buf, 1) == -9);
  assert(fs_lseek(b, INT32_MAX, 0) == INT32_MAX && fs_write(b, buf, 1) == -28);
  fs_cleanup();
  assert(!fs_remove("/ram/abc/b", 0));
  assert(!fs_remove("/ram/abc/nested", 1) && !fs_remove("/ram/abc", 1));
  for (int i = 0; i < 63; ++i) {
    snprintf(buf, sizeof buf, "/ram/node%d", i);
    int fd = fs_open(buf, CREATE);
    assert(fd == 3 && !fs_close(fd));
  }
  assert(fs_open("/ram/full", CREATE) == -28);
  // No spare node is required, even when replacing another file.
  assert(!fs_rename("/ram/node0", "/ram/moved"));
  assert(fs_stat("/ram/node0", &st) == -2 && !fs_stat("/ram/moved", &st));
  assert(fs_open("/ram/full", CREATE) == -28);
  int victim = fs_open("/ram/node1", XOS_O_WRONLY);
  assert(victim == 3 && fs_write(victim, buf, 1) == 1 && !fs_close(victim));
  assert(ram_used_kib() == PAGE / 1024);
  assert(!fs_rename("/ram/moved", "/ram/node1"));
  assert(!ram_used_kib() && !fs_stat("/ram/node1", &st) && !st.size);
  assert(!fs_mkdir("/ram/freed") && fs_open("/ram/full", CREATE) == -28);
  assert(!fs_remove("/ram/node5", 0) && !fs_mkdir("/ram/new"));
  puts("XILIANOS RAMFS CAPACITY PASS");
  return 0;
}
