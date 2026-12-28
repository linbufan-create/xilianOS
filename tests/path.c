// SPDX-License-Identifier: GPL-3.0-only
// No media. Model an unavailable card, including a forbidden mount on writes.
#include "../kernel/path.h"
#include "../kernel/vfs.h"
#include <assert.h>
#include <stdio.h>
#include <string.h>

static int probes;
static int absent(const char *path, struct xos_stat *st) {
  (void)path;
  (void)st;
  ++probes;
  return -5;
}
const struct fs_ops fat_ops = {.stat = absent};

static void resolve(const char *input, const char *expected) {
  char out[XOS_PATH_MAX];
  assert(!path_resolve(shell_cwd, input, out));
  assert(!strcmp(expected, out));
}

int main(void) {
  char out[XOS_PATH_MAX], name[XOS_PATH_INPUT], guest[XOS_PATH_MAX];
  assert(!strcmp(shell_cwd, "/sd"));
  resolve("ram", "/sd/ram");
  resolve("/sd/dev", "/sd/dev");
  resolve("dev", "/sd/dev");
  resolve("/sd/f", "/sd/f");
  assert(!probes);
  memset(name, 'a', sizeof name - 1);
  name[sizeof name - 1] = 0;
  assert(!path_resolve(shell_cwd, name, out));
  assert(strlen(out) + 1 == sizeof out && !strcmp(out + 4, name));
  assert(path_resolve(shell_cwd, "", out) == -2);
  assert(path_cd(shell_cwd, "/sd") == -5 && probes == 1);
  assert(!path_cd(shell_cwd, "/"));
  assert(!path_cd(shell_cwd, "ram"));
  assert(!fs_mkdir("/ram/test"));
  assert(!path_cd(shell_cwd, "test//."));
  assert(!strcmp(shell_cwd, "/ram/test"));
  assert(path_resolve(shell_cwd, name, out) == -36);
  assert(path_cd(shell_cwd, "missing/../") == -2);
  assert(path_cd(shell_cwd, "\\..") == -22);
  assert(!strcmp(shell_cwd, "/ram/test"));
  resolve("../../../../dev/./", "/dev");
  resolve("..///test//", "/ram/test/");
  resolve(".././test/.hidden", "/ram/test/.hidden");
  assert(path_rmdir("/dev", "/ram///test///", "/ram///test///", 0) == -16);
  assert(path_rmdir("/dev", "/ram/test/.", "/ram/test", 0) == -22);
  assert(!fs_mkdir("/ram/test/guest"));
  strcpy(guest, shell_cwd);
  assert(!path_cd(guest, "./guest"));
  assert(!strcmp(guest, "/ram/test/guest"));
  int fd = fs_open("/ram/test/guest/source", XOS_O_RDWR | XOS_O_CREAT);
  assert(fd == 3 && fs_write(fd, "file", 4) == 4 && !fs_close(fd));
  struct xos_stat st;
  assert(path_rename(guest, "", "new") == -2);
  assert(path_rename(guest, "source", "") == -2);
  assert(path_rename(guest, "absent", "source") == -2);
  assert(path_rename(guest, "source/", "new") == -20);
  assert(path_rename(guest, "source", "new/") == -20);
  assert(path_rename(guest, "source", "source/../new") == -20);
  assert(path_rename(guest, "source", "missing/../new") == -2);
  assert(path_rename(guest, "source", "bad\\name") == -22);
  assert(path_rename(guest, "source", "bad\nname") == -22);
  assert(path_rename(guest, "source", name) == -36);
  assert(path_rename(guest, "source", ".") == -21);
  assert(path_rename(guest, "source", "/ram") == -21);
  assert(path_rename(guest, "..", "source") == -95);
  assert(path_rename(guest, "source", "/ramdisk") == -18);
  assert(path_rename(guest, "source", "/sd/file") == -18);
  assert(path_rename(guest, "/dev/fb0", "source") == -18);
  assert(path_rename(guest, "/sd/file", "/old") == -30);
  assert(path_rename(guest, "/dev/fb0", "/dev/console") == -30);
  assert(!fs_stat("/ram/test/guest/source", &st) && st.size == 4);
  assert(!path_rename(guest, "source", "../guest/./source"));
  // Component length and full path length are separate limits.
  name[64] = 0;
  assert(path_rename(guest, "source", name) == -36);
  name[63] = 0;
  assert(!path_rename(guest, "./source", name));
  assert(!path_rename(guest, name, "../.desc.tmp"));
  assert(fs_stat("/ram/test/guest/source", &st) == -2);
  assert(!fs_stat("/ram/test/.desc.tmp", &st) && st.size == 4);
  // Different directory descriptors provide independent renameat bases.
  assert(!path_renameat(shell_cwd, ".desc.tmp", guest, "./desc"));
  assert(path_renameat(guest, "desc", shell_cwd, "missing/../new") == -2);
  assert(path_renameat(guest, "desc", "/sd", "file") == -18);
  assert(!fs_stat("/ram/test/guest/desc", &st) && st.size == 4);
  assert(!path_renameat("/sd", "/ram/test/guest/desc", "/dev", "/ram/test/.desc.tmp"));
  assert(fs_stat("/ram/test/guest/desc", &st) == -2);
  assert(!fs_stat("/ram/test/.desc.tmp", &st) && st.size == 4);
  assert(!strcmp(guest, "/ram/test/guest") && !strcmp(shell_cwd, "/ram/test"));
  assert(!fs_remove("/ram/test/.desc.tmp", 0));
  assert(path_rmdir(guest, "guest", guest, 0) == -16);
  assert(!path_cd(guest, "/dev"));
  assert(path_rmdir(guest, "guest", "/ram/test/guest/", "/ram/test/guest") == -16);
  assert(!path_rmdir(guest, "/ram/test/guest", "/ram/test/guest", 0));
  assert(!path_cd(shell_cwd, ".."));
  assert(!path_rmdir(shell_cwd, "test", "/ram/test", 0));
  assert(probes == 1);
  puts("XILIANOS PATH PASS");
}
