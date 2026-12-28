// SPDX-License-Identifier: GPL-3.0-only
// Exercise package ownership and failure paths without media or guest code.
#include "../kernel/app.h"
#include "../kernel/vfs.h"
#include <assert.h>
#include <stdio.h>
#include <string.h>

const struct fs_ops fat_ops = {0}, dev_ops = {0};
// A package transaction must never seek or write a device.
int dev_seek(struct file *f, unsigned pos) {
  (void)f;
  (void)pos;
  assert(0);
  return -1;
}
unsigned dev_identity(const char *path, const struct file *f) {
  (void)path;
  (void)f;
  assert(0);
  return 0;
}
static char reply[512];
static int launched;

void con_puts(const char *s) {
  assert(strlen(reply) + strlen(s) < sizeof reply);
  strcat(reply, s);
}

int run_app(char *args, int linux_abi, const char *executable) {
  assert(linux_abi && !strcmp(args, "echo check") && !strcmp(executable, "/ram/bin/echo"));
  ++launched;
  return 1;
}

static void command(char *line, const char *expected) {
  reply[0] = 0;
  assert(pkg_shell(line));
  assert(!strcmp(reply, expected));
}

static int create(const char *name) {
  int fd = fs_open(name, XOS_O_RDWR | XOS_O_CREAT | XOS_O_EXCL);
  assert(fd >= 3);
  return fd;
}

int main(void) {
  const char *tool = "/ram/bin/echo";
  struct xos_stat st;
  assert(!pkg_shell("xpmx") && !pkg_shell("echo-bad") && !pkg_shell("pacmanx"));
  const char *hint = "Stage the pacman ELF with scripts/stage_pacman.ps1\r\n";
  command("pacman -Q", hint);
  assert(!fs_mkdir("/ram/bin"));
  assert(!fs_close(create("/ram/bin/pacman")));
  command("pacman -Q", hint);
  assert(!launched && !fs_remove("/ram/bin/pacman", 0) && !fs_remove("/ram/bin", 1));
  int pool = create("/ram/pool");
  assert(fs_lseek(pool, 640*1024-1, 0) == 640*1024-1);
  assert(fs_write(pool, "X", 1) == 1);
  command("xpm -S echo", "Install failed\r\n");
  assert(fs_stat("/ram/bin", &st) == -2 && ram_used_kib() == 640 && !fs_active(4));
  assert(!fs_close(pool) && !fs_remove("/ram/pool", 0));
  // Exhaust VFS descriptors while keeping a pre-existing directory.
  assert(!fs_mkdir("/ram/bin"));
  for (int fd = 3; fd <= 6; ++fd) assert(fs_open("/ram", XOS_O_DIRECTORY) == fd);
  command("xpm -S echo", "Cannot create package file\r\n");
  assert(!fs_stat("/ram/bin", &st) && st.type == XOS_DT_DIR);
  assert(fs_stat(tool, &st) == -2);
  fs_cleanup();
  command("xpm -S echo", "Installed /ram/bin/echo\r\n");
  assert(ram_installed(tool) && !fs_active(3));
  command("echo check", "");
  assert(launched == 1);
  int fd = fs_open(tool, XOS_O_RDWR);
  assert(fd == 3);
  unsigned mode, links;
  assert(ram_identity(NULL, fs_file(fd), &mode, &links) > 0 && mode == 0755);
  command("xpm -R echo", "Remove failed\r\n");
  assert(fs_lseek(fd, 640*1024, 0) == 640*1024);
  assert(fs_write(fd, "x", 1) == -28 && ram_installed(tool));
  assert(!fs_lseek(fd, 0, 0));
  assert(fs_write(fd, "x", 1) == 1 && !ram_installed(tool));
  assert(!fs_close(fd));
  command("echo check", "Install with xpm -S echo\r\n");
  command("xpm -R echo", "Not installed\r\n");
  assert(launched == 1 && !fs_remove(tool, 0));
  command("xpm -S echo", "Installed /ram/bin/echo\r\n");
  // Unlink an open executable and immediately replace the same name.
  fd = fs_open(tool, 0);
  assert(fd == 3 && !ram_unlink("/bin/echo"));
  assert(!fs_close(create(tool)) && !ram_installed(tool));
  command("xpm -R echo", "Not installed\r\n");
  assert(!fs_close(fd) && !fs_remove(tool, 0));
  assert(!ram_used_kib() && !fs_remove("/ram/bin", 1));
  puts("XILIANOS PACKAGE OWNERSHIP PASS");
}
