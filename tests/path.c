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
  assert(path_rmdir("/dev", "/ram///test///", "/ram///test///") == -16);
  assert(path_rmdir("/dev", "/ram/test/.", "/ram/test") == -22);
  assert(!fs_mkdir("/ram/test/guest"));
  strcpy(guest, shell_cwd);
  assert(!path_cd(guest, "./guest"));
  assert(!strcmp(guest, "/ram/test/guest"));
  assert(path_rmdir(guest, "guest", guest) == -16);
  assert(!path_cd(guest, "/dev"));
  assert(!path_rmdir(guest, "/ram/test/guest", "/ram/test/guest"));
  assert(!path_cd(shell_cwd, ".."));
  assert(!path_rmdir(shell_cwd, "test", "/ram/test"));
  assert(probes == 1);
  puts("XILIANOS PATH PASS");
}
