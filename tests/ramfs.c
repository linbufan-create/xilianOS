// SPDX-License-Identifier: GPL-3.0-only
// Use the production VFS and RAMFS with ordinary host memory in place of SDRAM.
#include "../kernel/vfs.h"
#include <assert.h>
#include <stdio.h>
#include <string.h>

const struct fs_ops fat_ops = {0};
enum { CAP = 640 * 1024, PAGE = 4096 };
#define CREATE (XOS_O_CREAT | XOS_O_RDWR)

int main(void) {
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
