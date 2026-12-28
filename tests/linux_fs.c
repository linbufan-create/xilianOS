// SPDX-License-Identifier: GPL-3.0-only
// Exercise the kernel Linux file adapter against RAMFS without a board.
#include "../kernel/linux_fs.h"
#include "../kernel/path.h"
#include "../kernel/vfs.h"
#include "../kernel/video.h"
#include <assert.h>
#include <stdio.h>
#include <string.h>

extern void set_board(unsigned version);

// Model a read-only FAT file whose size overflows narrow stat.
static int fat_lookup(const char *path, struct xos_stat *st) {
  int root = !strcmp(path, "/");
  if (!root && strcmp(path, "/large")) return -2;
  st->type = root ? XOS_DT_DIR : XOS_DT_REG;
  st->size = root ? 0 : UINT32_MAX;
  return 0;
}
static int fat_open(struct file *f, const char *path) {
  if (strcmp(path, "/large")) return -2;
  f->budget = 4;
  return 0;
}

static int fat_close(struct file *f) { (void)f; return 0; }
static unsigned fat_size(struct file *f) { (void)f; return UINT32_MAX; }

static int fat_read(struct file *f, void *buf, unsigned n) {
  // During every callback even a second descriptor still sees offset 7.
  assert(fs_file(3)->pos == 7 && f->budget > 1);
  --f->budget;
  if (f->pos == 11) return -5;
  assert(f->pos == UINT32_MAX - 2 || f->pos == 7);
  memset(buf, (unsigned char)f->pos, n);
  return n;
}

const struct fs_ops fat_ops = {
  .stat = fat_lookup, .open = fat_open, .close = fat_close, .size = fat_size, .read = fat_read
};
static unsigned word(const unsigned char *p) {
  unsigned value;
  memcpy(&value, p, 4);
  return value;
}

static void rename_open_files(void) {
  unsigned char p[96];
  assert(!fs_mkdir("/ram/pkg"));
  int src = linux_open("/ram/tmp", XOS_O_CREAT | XOS_O_RDWR, 0600);
  int dst = linux_open("/ram/pkg/desc", XOS_O_CREAT | XOS_O_RDWR, 0755);
  int alias = linux_dup(dst, 0, 0, 41);
  int other = linux_open("/ram/pkg/desc", 0, 0);
  assert(src == 3 && dst == 4 && alias == 5 && other == 6);
  assert(fs_write(linux_resolve(src), "new", 3) == 3);
  assert(fs_write(linux_resolve(dst), "old", 3) == 3);
  assert(!linux_stat(NULL, src, p, 1));
  unsigned fresh = word(p+88);
  assert(!linux_stat(NULL, dst, p, 1));
  unsigned old = word(p+88);
  assert(old != fresh && ram_used_kib() == 8);
  assert(!fs_rename("/ram/tmp", "/ram/pkg/desc"));
  assert(linux_stat("/ram/tmp", 0, p, 1) == -2);
  assert(!linux_stat("/ram/pkg/desc", 0, p, 1));
  assert(word(p+88) == fresh && word(p+20) == 1 && (word(p+16) & 0777) == 0600);
  assert(!linux_stat(NULL, src, p, 1) && word(p+88) == fresh && word(p+20) == 1);
  assert(!linux_stat(NULL, alias, p, 1) && word(p+88) == old && !word(p+20));
  assert(!linux_stat(NULL, other, p, 0) && word(p+4) == old && !(word(p+8) >> 16));
  int current = linux_open("/ram/pkg/desc", 0, 0);
  assert(current == 7 && linux_seek(src, 0, 1) == 3 && linux_seek(alias, 0, 1) == 3);
  assert(fs_write(linux_resolve(src), "!", 1) == 1);
  assert(fs_write(linux_resolve(alias), "?", 1) == 1);
  assert(fs_read(linux_resolve(current), p, sizeof p) == 4 && !memcmp(p, "new!", 4));
  assert(fs_read(linux_resolve(other), p, sizeof p) == 4 && !memcmp(p, "old?", 4));
  assert(!linux_close(dst) && !linux_close(alias) && ram_used_kib() == 8);
  assert(!linux_close(other) && ram_used_kib() == 4);
  assert(!linux_close(src) && !linux_close(current));
  int dir = linux_open("/ram/pkg", 0, 0);
  assert(dir == 3 && linux_dents(dir, p, sizeof p, 1) == 72);
  assert(word(p+48) == fresh && !strcmp((char *)p+67, "desc"));
  assert(!linux_close(dir) && !ram_unlink("/pkg/desc") && !ram_used_kib());
  assert(!fs_remove("/ram/pkg", 1));
}

static void directory_bases(void) {
  const char *base;
  const char *cwd = "/ram/right";
  assert(!linux_path_base(LINUX_AT_FDCWD, "child", cwd, &base) && !strcmp(base, cwd));
  assert(!linux_path_base(99, "/ram", cwd, &base));
  assert(linux_path_base(99, "child", cwd, &base) == -9);
  for (unsigned i = 0; i < 3; ++i)
    assert(linux_path_base(i, "child", cwd, &base) == -20);
  assert(!fs_mkdir("/ram/left") && !fs_mkdir(cwd));
  char path[] = "/ram/left/";
  int left = linux_open(path, XOS_O_DIRECTORY | 0x80000, 0);
  int right = linux_open(cwd, 0, 0); // Read-only directory without O_DIRECTORY.
  assert(left == 3 && right == 4);
  memset(path, 0, sizeof path); // The caller can reuse its path buffer.
  int alias = linux_dup(left, 13, 0, 63);
  unsigned char p[24];
  assert(alias == 13 && linux_dents(left, p, sizeof p, 1) == 24);
  assert(!linux_close(left));
  assert(linux_path_base(left, "child", cwd, &base) == -9);
  assert(!linux_path_base(alias, "../right", cwd, &base) && !strcmp(base, "/ram/left"));
  assert(linux_seek(alias, 0, 1) == 1 && fs_remove("/ram/left", 1) == -16);
  int file = linux_open("/ram/file", XOS_O_CREAT | XOS_O_RDWR, 0600);
  assert(file == left && linux_path_base(file, "child", cwd, &base) == -20);
  assert(fs_remove("/ram/file", 1) == -20 && fs_remove("/ram/file", 0) == -16);
  assert(!linux_path_base(file, "/ram/left", cwd, &base));
  assert(!linux_path_base(alias, "child", cwd, &base) && !strcmp(base, "/ram/left"));
  assert(!linux_close(file) && !ram_unlink("/file"));
  // Rebind the alias to another open description and reuse the freed slot.
  assert(linux_dup(right, alias, 0, 63) == alias && !linux_close(right));
  assert(!fs_remove("/ram/left", 1));
  int root = linux_open("/ram/", 0, 0);
  assert(root == 3 && !linux_path_base(root, "child", cwd, &base) && !strcmp(base, "/ram"));
  assert(!linux_path_base(alias, "child", "/sd", &base) && !strcmp(base, cwd));
  assert(!linux_close(root) && !linux_close(alias) && !fs_remove(cwd, 1));

  // Bypass path_resolve to exercise the descriptor's own copy bound.
  char long_path[XOS_PATH_MAX + 1];
  memcpy(long_path, "/ram", 4);
  memset(long_path + 4, '/', sizeof long_path - 5);
  long_path[XOS_PATH_MAX] = 0;
  assert(linux_open(long_path, XOS_O_DIRECTORY, 0) == -36 && !fs_active(3));
}

static void directory_changes(void) {
  char cwd[XOS_PATH_MAX] = "/sd";
  unsigned char entry[24];
  assert(linux_fchdir(LINUX_AT_FDCWD, cwd) == -9);
  assert(linux_fchdir(1, cwd) == -20 && !strcmp(cwd, "/sd"));
  assert(!fs_mkdir("/ram/d"));
  int dir = linux_open("/ram/d/", 0, 0);
  assert(dir == 3 && linux_dup(dir, 0, 0, 63) == 0);
  assert(linux_dents(dir, entry, sizeof entry, 1) == 24);
  assert(!linux_close(dir) && linux_fchdir(dir, cwd) == -9);
  assert(!strcmp(cwd, "/sd"));
  assert(!linux_fchdir(0, cwd) && !strcmp(cwd, "/ram/d"));
  assert(linux_seek(0, 0, 1) == 1 && !linux_close(0));

  // Both the old slot and descriptor zero are reused. A regular file
  // must not inherit a directory path, and an error must preserve cwd.
  int file = linux_open("/ram/reg", XOS_O_CREAT | XOS_O_RDWR, 0600);
  assert(file == 0 && linux_resolve(file) == 3 && linux_fchdir(file, cwd) == -20);
  assert(!strcmp(cwd, "/ram/d") && !linux_close(file) && !ram_unlink("/reg"));
  int dev = linux_open("/dev/", XOS_O_DIRECTORY, 0);
  assert(dev == 0 && !strcmp(cwd, "/ram/d"));
  assert(!linux_fchdir(dev, cwd) && !strcmp(cwd, "/dev"));
  assert(!linux_close(dev) && !fs_remove("/ram/d", 1));
  linux_fd_begin();
  assert(linux_fchdir(0, cwd) == -20 && linux_fchdir(dir, cwd) == -9);
  assert(!strcmp(cwd, "/dev"));
}

static void creation_masks(void) {
  unsigned char st[96];
  linux_fd_begin();
  const unsigned create = XOS_O_CREAT | XOS_O_RDWR;
  unsigned old = 0022;
  // Every permission bit must be independently maskable, including
  // group/other write. High bits are neither stored nor returned.
  for (unsigned mask = 0; mask <= 0777; ++mask) {
    assert(linux_umask(mask | ~0777u) == (int)old);
    old = mask;
    int fd = linux_open("/ram/masked", create, 07777);
    assert(fd == 3 && !linux_stat(NULL, fd, st, 1));
    assert(word(st+16) == (0100000 | (0777 ^ mask)));
    assert(!linux_close(fd) && !ram_unlink("/masked"));
    assert(!linux_mkdir("/ram/masked", 07777));
    assert(linux_mkdir("/ram/masked", 0) == -17);
    assert(!linux_stat("/ram/masked", 0, st, 1));
    assert(word(st+16) == (0040000 | (0777 ^ mask)));
    assert(!fs_remove("/ram/masked", 1));
  }

  // The native path must ignore a guest's mask. Reopening a file with
  // O_CREAT or truncating it still preserves the original permissions.
  assert(linux_mkdir("/sd/masked", 0777) == -30);
  assert(linux_mkdir("/dev/masked", 0777) == -30);
  assert(!fs_mkdir("/ram/native"));
  assert(!linux_stat("/ram/native", 0, st, 1) && word(st+16) == 0040755);
  int raw = fs_open("/ram/native/item", create);
  assert(raw >= 3 && !fs_close(raw));
  int fd = linux_open("/ram/native/item", create | XOS_O_TRUNC, 0);
  assert(fd == 3 && !linux_stat(NULL, fd, st, 1) && word(st+16) == 0100644);
  assert(!linux_close(fd) && !ram_unlink("/native/item"));
  assert(!fs_remove("/ram/native", 1));
  linux_fd_begin();
  assert(linux_umask(0022) == 0022);
}

static void change_modes(void) {
  unsigned char st[96];
  const char *item = "/ram/modes/item";
  linux_fd_begin();
  assert(linux_chmod(NULL, 0, 0777) == -1 && linux_chmod(NULL, 3, 0777) == -9);
  assert(linux_chmod("/", 0, 0777) == -30 && linux_chmod("/sd/large", 0, 0) == -30);
  assert(linux_chmod("/sd/missing", 0, 0) == -2 && linux_chmod("/dev", 0, 0) == -1);
  assert(linux_chmod("/ram", 0, 0) == -1 && linux_chmod("/ram/no", 0, 0) == -2);
  int root = linux_open("/ram", XOS_O_DIRECTORY, 0);
  assert(root == 3 && linux_chmod(NULL, root, 0700) == -1 && !linux_close(root));
  assert(!fs_mkdir("/ram/modes"));
  int dir = linux_open("/ram/modes", XOS_O_DIRECTORY, 0);
  int fd = linux_open(item, XOS_O_CREAT | XOS_O_RDWR, 0644);
  assert(dir == 3 && fd == 4 && linux_dup(fd, 1, 0, 63) == 1);
  assert(!linux_close(fd) && linux_chmod(NULL, fd, 0) == -9);
  assert(linux_umask(0777) == 0022);
  assert(!linux_chmod("/ram/modes/", 0, 0700));
  assert(!linux_stat(NULL, dir, st, 1) && word(st+16) == 0040700);
  assert(!linux_chmod(NULL, dir, 07777));
  assert(!linux_stat("/ram/modes", 0, st, 1) && word(st+16) == 0040777);
  assert(!linux_close(dir));
  assert(!linux_chmod(NULL, 1, 0106755) && ram_executable(item) && !ram_installed(item));
  assert(!linux_stat(item, 0, st, 1) && word(st+16) == 0100755);
  assert(!linux_chmod(item, 0, 0600) && !ram_executable(item));
  assert(linux_access(NULL, 1, 1) == -13);
  assert(!ram_unlink("/modes/item") && linux_chmod(item, 0, 0) == -2);
  int next = linux_open(item, XOS_O_CREAT | XOS_O_RDWR, 0777);
  assert(next == 3 && !linux_chmod(NULL, 1, 0711));
  assert(!linux_stat(NULL, 1, st, 1) && word(st+16) == 0100711 && !word(st+20));
  assert(!linux_stat(item, 0, st, 1) && word(st+16) == 0100000 && word(st+20) == 1);
  ram_mark_installed(fs_file(linux_resolve(next)));
  assert(linux_chmod(NULL, next, 0) == -1 && linux_chmod(item, 0, 0700) == -1);
  assert(ram_installed(item) && !linux_stat(item, 0, st, 1) && word(st+16) == 0100755);
  assert(!linux_close(1) && !linux_close(next) && !ram_unlink("/modes/item"));
  assert(!fs_remove("/ram/modes", 1));
}

static void access_checks(void) {
  unsigned char st[96];
  linux_fd_begin();
  assert(!linux_access("/ram", 0, 7) && !linux_access(NULL, 0, 6));
  assert(linux_access(NULL, 1, 1) == -13 && linux_access(NULL, 3, 0) == -9);
  assert(linux_access("/ram/missing", 0, 8) == -22);
  assert(linux_access("/ram/missing", 0, 0) == -2);
  // Owner permissions win even when group and other bits are set.
  for (unsigned owner = 0; owner < 8; ++owner) {
    int fd = linux_open("/ram/check", XOS_O_CREAT | XOS_O_RDWR, (owner << 6) | 0055);
    assert(fd == 3);
    assert(linux_seek(fd, 7, 0) == 7);
    for (unsigned request = 0; request < 8; ++request) {
      int expected = (request & ~owner) ? -13 : 0;
      assert(linux_access("/ram/check", 0, request) == expected);
      assert(linux_access(NULL, fd, request) == expected);
    }
    assert(linux_seek(fd, 0, 1) == 7);
    assert(!linux_close(fd) && !ram_unlink("/check"));
  }

  assert(!linux_access("/sd", 0, 5) && linux_access("/", 0, 2) == -30);
  assert(linux_stat("/sd/large", 0, st, 0) == -75);
  assert(!linux_access("/sd/large", 0, 4) && linux_access("/large", 0, 1) == -13);
  assert(linux_access("/sd/large", 0, 6) == -30 && linux_access("/sd/missing", 0, 2) == -2);
  assert(!linux_access("/dev", 0, 5) && linux_access("/dev", 0, 2) == -13);
  set_board(0);
  video_init();
  assert(linux_access("/dev/fb0", 0, 0) == -19 && linux_access("/dev/console", 0, 2) == -19);
  set_board(2);
  video_init();
  assert(linux_access("/dev/console", 0, 4) == -13 && !linux_access("/dev/console", 0, 2));
  assert(!linux_access("/dev/fb0", 0, 6) && linux_access("/dev/fb0", 0, 1) == -13);
  int output = linux_open("/dev/console", XOS_O_WRONLY, 0);
  assert(output == 3 && linux_access(NULL, output, 6) == -13);
  assert(linux_chmod("/dev/console", 0, 0) == -1 && linux_chmod(NULL, output, 0) == -1);
  assert(!linux_access(NULL, output, 2) && !linux_close(output));
}

static void positioned_io(void) {
  unsigned char buf[4101];
  linux_fd_begin();
  assert(linux_positioned(0, 0, buf, 1, 0, 0) == -29);
  assert(linux_positioned(1, 1, buf, 1, 0, 0) == -29);
  assert(linux_positioned(3, 0, buf, 1, 0, 0) == -9);
  int fd = linux_open("/ram/image", XOS_O_CREAT | XOS_O_RDWR, 0755);
  int alias = linux_dup(fd, 0, 0, 63);
  assert(fd == 3 && alias == 0 && linux_seek(alias, 27, 0) == 27);
  memset(buf, 'a', sizeof buf);
  assert(linux_positioned(alias, 1, buf, sizeof buf, 0, 0) == sizeof buf);
  struct file *f = fs_file(linux_resolve(fd));
  ram_mark_installed(f);
  // No error, zero-length call or out-of-range request may write a byte
  // or invalidate the XPM marker. A real write must invalidate it.
  assert(linux_positioned(fd, 0, NULL, 1, 0, 0) == -14);
  assert(linux_positioned(fd, 1, NULL, 1, 0, 0) == -14);
  assert(linux_positioned(fd, 1, buf, 1, 42, 1) == -28);
  assert(linux_positioned(fd, 1, buf, 1, UINT32_MAX, 0) == -28);
  assert(linux_positioned(fd, 1, buf, 1, 0, UINT32_MAX) == -22);
  assert(linux_positioned(fd, 1, buf, 2, UINT32_MAX - 1, INT32_MAX) == -22);
  assert(!linux_positioned(fd, 1, NULL, 0, UINT32_MAX, INT32_MAX));
  assert(!linux_positioned(fd, 0, buf, 1, 42, 1));
  assert(ram_installed("/ram/image") && f->pos == 27);
  memset(buf, 0, sizeof buf);
  assert(linux_positioned(fd, 0, buf, sizeof buf, 1, 0) == 4096);
  assert(buf[0] == 'a' && buf[4095] == 'a' && !buf[4096]);
  assert(!linux_fcntl(alias, 4, XOS_O_APPEND));
  assert(linux_positioned(fd, 1, "b", 1, 0, 1) == 1);
  assert(!ram_installed("/ram/image") && f->pos == 27);
  assert(linux_positioned(alias, 0, buf, 8, sizeof buf - 1, 0) == 2);
  assert(!memcmp(buf, "ab", 2) && f->pos == 27);
  assert(!linux_close(fd) && !linux_close(alias) && !ram_unlink("/image"));

  linux_fd_begin();
  fd = linux_open("/sd/large", 0, 0);
  alias = linux_dup(fd, 0, 0, 41);
  assert(fd == 3 && alias == 4 && linux_seek(fd, 7, 0) == 7);
  assert(linux_positioned(fd, 1, buf, 1, 0, 0) == -9);
  assert(linux_positioned(alias, 0, buf, 4, UINT32_MAX - 2, 0) == 2);
  assert(buf[0] == 253 && buf[1] == 253);
  assert(!linux_positioned(fd, 0, buf, 4, 7, 1));
  assert(linux_positioned(fd, 0, buf, 4, 11, 0) == -5);
  assert(linux_seek(alias, 0, 1) == 7 && fs_file(3)->budget == 2);
  assert(fs_read(3, buf, 1) == 1 && buf[0] == 7 && fs_file(3)->budget == 1);
  assert(linux_seek(alias, 0, 1) == 8 && !linux_close(alias) && !linux_close(fd));

  set_board(2);
  video_init();
  fd = linux_open("/dev/console", XOS_O_WRONLY, 0);
  assert(fd == 3 && linux_positioned(fd, 1, "!", 1, 0, 0) == -29 && !linux_close(fd));
  fd = linux_open("/dev/fb0", XOS_O_RDWR, 0);
  assert(fd == 3 && linux_seek(fd, 10, 0) == 10);
  assert(linux_positioned(fd, 1, "xy", 2, FB_SIZE - 1, 0) == 1);
  assert(linux_positioned(fd, 0, buf, 2, FB_SIZE - 1, 0) == 1 && buf[0] == 'x');
  assert(linux_positioned(fd, 1, "z", 1, FB_SIZE, 0) == -28);
  assert(linux_seek(fd, 0, 1) == 10 && !linux_close(fd));
}

static void close_on_exec(void) {
  enum { CLOEXEC = 0x80000, GETFD = 1, SETFD = 2, GETFL = 3, DUPFD_CLOEXEC = 1030 };
  unsigned char entry[24];
  char cwd[XOS_PATH_MAX] = "/sd";
  linux_fd_begin();
  assert(!ram_used_kib() && linux_umask(0077) == 0022);
  assert(!linux_mkdir("/ram/run", 0777));
  int dir = linux_open("/ram/run", XOS_O_DIRECTORY | CLOEXEC, 0);
  assert(dir == 3 && linux_dup(dir, 0, 0, 41) == 4);
  assert(!linux_fchdir(dir, cwd) && linux_dents(dir, entry, sizeof entry, 1) == 24);
  int drop = linux_open("/ram/run/drop", XOS_O_CREAT | XOS_O_RDWR | CLOEXEC, 0666);
  int keep = linux_open("/ram/run/keep", XOS_O_CREAT | XOS_O_RDWR | XOS_O_APPEND, 0666);
  assert(drop == 5 && keep == 6);
  assert(fs_write(linux_resolve(drop), "x", 1) == 1 && !ram_unlink("/run/drop"));
  assert(fs_write(linux_resolve(keep), "abc", 3) == 3 && !ram_unlink("/run/keep"));
  assert(ram_used_kib() == 8);
  assert(linux_fcntl(drop, DUPFD_CLOEXEC, 31) == 31);
  assert(linux_dup(keep, 0, CLOEXEC, 330) == 0);
  assert(linux_fcntl(keep, DUPFD_CLOEXEC, 12) == 12 && !linux_fcntl(12, SETFD, 0));
  assert(!linux_fcntl(1, SETFD, 1) && linux_dup(1, 17, 0, 63) == 17);

  linux_fs_exec();
  assert(linux_resolve(0) == -9 && linux_resolve(1) == -9 && linux_resolve(2) == 2);
  assert(linux_resolve(17) == 1 && linux_fcntl(17, GETFD, 0) == 0);
  assert(linux_resolve(dir) == -9 && linux_resolve(drop) == -9 && linux_resolve(31) == -9);
  assert(!strcmp(cwd, "/ram/run") && linux_umask(0022) == 0077);
  assert(linux_dents(4, entry, sizeof entry, 1) == 24 && !strcmp((char *)entry+19, ".."));
  assert(ram_used_kib() == 4 && linux_fcntl(12, GETFL, 0) == (XOS_O_RDWR | XOS_O_APPEND));
  assert(linux_seek(keep, 0, 1) == 3 && linux_seek(12, -1, 1) == 2);
  assert(linux_seek(keep, 0, 1) == 2 && !linux_fcntl(12, GETFD, 0));

  // Reuse descriptor zero and the released VFS slot. Neither should
  // inherit the old close-on-exec bit or the deleted file's position.
  assert(linux_open("/ram/run/new", XOS_O_CREAT | XOS_O_RDWR, 0600) == 0);
  assert(linux_resolve(0) == 4 && !linux_seek(0, 0, 1));
  assert(!linux_fcntl(keep, SETFD, 1) && !linux_fcntl(12, SETFD, 1));
  linux_fs_exec();
  assert(linux_resolve(0) == 4 && linux_resolve(1) == -9 && !ram_used_kib());
  assert(linux_close(keep) == -9 && linux_close(12) == -9);
  assert(!linux_close(17) && !linux_close(4) && !linux_close(0));
  assert(!ram_unlink("/run/new") && !fs_remove("/ram/run", 1));
}

#ifndef XOS_NO_FORK
static void fork_descriptors(void) {
  enum { GETFD = 1, SETFD = 2, GETFL = 3, SETFL = 4, DUPFD_CLOEXEC = 1030 };
  unsigned char entry[24];
  linux_fd_begin();
  assert(linux_umask(0077) == 0022);
  int fd = linux_open("/ram/parent", XOS_O_CREAT | XOS_O_RDWR, 0600);
  int dir = linux_open("/ram", XOS_O_DIRECTORY, 0);
  assert(fd == 3 && dir == 4 && linux_fcntl(fd, DUPFD_CLOEXEC, 31) == 31);
  assert(fs_write(3, "abc", 3) == 3 && !linux_seek(fd, 0, 0));
  assert(!ram_unlink("/parent") && ram_used_kib() == 4);

  linux_fds_fork();
  assert(linux_umask(0002) == 0077);
  assert(fs_read(linux_resolve(31), entry, 1) == 1 && entry[0] == 'a');
  assert(!linux_fcntl(fd, SETFL, XOS_O_APPEND) && !linux_fcntl(fd, SETFD, 1));
  assert(linux_dents(dir, entry, sizeof entry, 1) == 24 && !linux_close(dir));
  linux_fs_exec();
  assert(linux_resolve(fd) == -9 && linux_resolve(31) == -9 && ram_used_kib() == 4);

  // A reused child descriptor gets a fresh raw slot. Both aliases of the
  // unlinked child file disappear on exit, without releasing the parent.
  int child = linux_open("/ram/child", XOS_O_CREAT | XOS_O_RDWR, 0600);
  assert(child == fd && linux_resolve(child) == 5 && linux_dup(child, 1, 0, 63) == 1);
  assert(fs_write(5, "x", 1) == 1 && !ram_unlink("/child") && ram_used_kib() == 8);
  linux_fds_resume();
  assert(!fs_active(5) && ram_used_kib() == 4 && linux_resolve(1) == 1);
  assert(linux_umask(0022) == 0077 && linux_resolve(fd) == 3 && linux_resolve(31) == 3);
  assert(!linux_fcntl(fd, GETFD, 0) && linux_fcntl(31, GETFD, 0) == 1);
  assert(linux_fcntl(31, GETFL, 0) == (XOS_O_RDWR | XOS_O_APPEND));
  assert(fs_read(3, entry, 1) == 1 && entry[0] == 'b');
  assert(linux_dents(dir, entry, sizeof entry, 1) == 24 && !strcmp((char *)entry+19, ".."));
  assert(!linux_close(fd) && !linux_close(31) && !linux_close(dir) && !ram_used_kib());

  // Close-on-exec drops only this table's aliases. The suspended parent
  // keeps its reader alive and sees child output after resumption.
  linux_fd_begin();
  int pair[2];
  assert(!linux_pipe(pair, 0x80000) && pair[0] == 3 && pair[1] == 4);
  linux_fds_fork();
  assert(linux_dup(4, 1, 0, 63) == 1);
  linux_fs_exec();
  assert(linux_resolve(3) == -9 && linux_resolve(4) == -9);
  assert(linux_resolve(1) == LINUX_PIPE_W && linux_pipe_io(LINUX_PIPE_W, 1, "p", 1) == 1);
  linux_fds_resume();
  assert(linux_resolve(1) == 1 && linux_resolve(3) == LINUX_PIPE_R);
  assert(linux_fcntl(4, GETFD, 0) == 1 && !linux_close(4));
  assert(linux_pipe_io(LINUX_PIPE_R, 0, entry, 2) == 1 && entry[0] == 'p');
  assert(!linux_pipe_io(LINUX_PIPE_R, 0, entry, 1) && !linux_close(3));
  assert(!linux_pipe(pair, 0x80000));
  linux_fs_exec();
  assert(!linux_pipe(pair, 0) && !linux_pipe_bytes());
  assert(!linux_close(pair[0]) && !linux_close(pair[1]));

  // Starting another application must drop stale suspended references.
  assert(linux_open("/ram", 0, 0) == 3);
  linux_fds_fork();
  fs_cleanup();
  linux_fd_begin();
  assert(linux_open("/ram", 0, 0) == 3 && !linux_close(3) && !fs_active(3));
}
#endif

int main(void) {
  unsigned char data[513], *p = data + 1;
  linux_fd_begin();
  assert(linux_seek(0, 0, 0) == -29);
  assert(!linux_stat(NULL, 1, p, 0) && (word(p+8) & 0170000) == 0020000);
  assert(linux_close(0) == 0);
  int a = linux_open("/ram/a", 0x80042, 0666);
  assert(a == 0 && linux_fcntl(a, 1, 0) == 1);
  assert(linux_dup(a, 0, 0, 41) == 3 && linux_fcntl(3, 1, 0) == 0);
  assert(linux_fcntl(a, 1030, 12) == 12 && linux_fcntl(12, 1, 0) == 1);
  assert(linux_fcntl(a, 0, 12) == 13 && linux_fcntl(13, 1, 0) == 0);
  assert(!linux_fcntl(12, 2, 0) && linux_fcntl(a, 1, 0) == 1);
  assert(!linux_fcntl(3, 4, 1024) && linux_fcntl(a, 3, 0) == 1026);
  assert(linux_fcntl(a, 0, 32) == -22);
  assert(linux_dup(32, a, 0, 63) == -9 && linux_resolve(a) == 3);
  assert(linux_dup(a, 32, 0, 63) == -9);
  assert(linux_dup(a, 9, 2, 330) == -22);
  for (int i = 4; i < 32; ++i)
    if (i != 12 && i != 13) assert(linux_dup(a, 0, 0, 41) == i);
  assert(linux_dup(a, 0, 0, 41) == -24);
  assert(linux_open("/ram/b", 66, 0600) == -24);
  assert(!linux_access("/ram/a", 0, 6) && !linux_access(NULL, 12, 6));
  assert(!linux_chmod("/ram/a", 0, 0500) && linux_access(NULL, 12, 2) == -13);
  assert(!linux_chmod(NULL, 12, 0644) && !linux_access("/ram/a", 0, 6));
  struct xos_stat st;
  assert(fs_stat("/ram/b", &st) == -2);
  for (unsigned i = 3; i < 32; ++i) assert(!linux_close(i));
  assert(fs_write(linux_resolve(a), "abc", 3) == 3);
  assert(linux_seek(a, -4, 2) == -22 && linux_seek(a, 0, 1) == 3);
  assert(linux_seek(a, INT32_MAX, 0) == INT32_MAX);
  assert(linux_seek(a, 1, 1) == -75 && linux_seek(a, 0, 1) == INT32_MAX);
  assert(linux_seek(a, 0, 9) == -22);
  assert(!linux_stat(NULL, a, p, 0));
  unsigned ino = word(p+4);
  assert((word(p+8) & 0777) == 0644 && word(p+20) == 3);
  assert(fs_remove("/ram/a", 0) == -16);
  assert(!ram_unlink("/a") && fs_stat("/ram/a", &st) == -2);
  assert(linux_open("/ram/a", 66, 0600) == 3);
  assert(!linux_stat("/ram/a", 0, p, 0) && word(p+4) != ino && !word(p+20));
  assert(!linux_stat(NULL, a, p, 1) && word(p+88) == ino && !word(p+20));
  assert(!linux_close(a) && linux_close(a) == -9);
  assert(linux_open("/ram/b", 66, 0600) == 0);
  assert(linux_open("/ram/c", 66, 0600) == 4);
  int dir = linux_open("/ram", 0, 0);
  assert(dir == 5 && linux_open("/ram/a", 0, 0) == -24);
  assert(!linux_access("/ram/a", 0, 6) && !linux_access(NULL, dir, 7));
  int alias = linux_dup(dir, 0, 0, 41);
  assert(alias == 6);
  assert(linux_dents(dir, p, 15, 0) == -22 && !linux_seek(dir, 0, 1));
  memset(data, 0xaa, sizeof data);
  assert(linux_dents(alias, p, 32, 0) == 32);
  assert(data[0] == 0xaa && p[32] == 0xaa);
  assert(!strcmp((char *)p+10, ".") && !strcmp((char *)p+26, ".."));
  assert(p[15] == 4 && p[31] == 4 && word(p+20) == 2);
  assert(linux_seek(dir, 0, 1) == 2 && linux_dents(dir, p, 14, 0) == -22);
  assert(linux_dents(alias, p, 16, 0) == 16 && p[15] == 8);
  unsigned first = word(p);
  assert(word(p+4) == 3 && linux_seek(alias, 2, 0) == 2);
  assert(linux_dents(dir, p, 23, 1) == -22);
  assert(linux_dents(dir, p, 512, 1) == 72);
  assert(word(p) == first && word(p+8) == 3 && p[16] == 24 && p[18] == 8);
  assert(!linux_dents(alias, p, 512, 1));
  assert(!linux_seek(dir, 0, 0) && linux_dents(alias, p, 512, 0) == 80);
  assert(linux_seek(dir, 6, 0) == -22 && linux_seek(dir, 0, 1) == 5);
  fs_cleanup();
  linux_fd_begin();
  assert(linux_resolve(0) == 0 && linux_resolve(6) == -9);
  assert(!fs_remove("/ram/a", 0) && !fs_remove("/ram/b", 0) && !fs_remove("/ram/c", 0));
  rename_open_files();
  directory_bases();
  directory_changes();
  creation_masks();
  change_modes();
  access_checks();
  positioned_io();
  close_on_exec();
#ifndef XOS_NO_FORK
  fork_descriptors();
  puts("XILIANOS LINUX FORK DESCRIPTORS HOST PASS");
#endif
  puts("XILIANOS LINUX CLOSE ON EXEC HOST PASS");
  puts("XILIANOS LINUX POSITIONED HOST PASS");
  puts("XILIANOS LINUX CHMOD HOST PASS");
  puts("XILIANOS LINUX UMASK HOST PASS");
  puts("XILIANOS LINUX ACCESS HOST PASS");
  puts("XILIANOS LINUX FCHDIR HOST PASS");
  puts("XILIANOS LINUX FD AND DIRECTORY HOST PASS");
}
