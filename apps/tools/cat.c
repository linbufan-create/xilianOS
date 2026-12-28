// SPDX-License-Identifier: GPL-3.0-only
// Concatenate regular files. The serial shell needs a terminating command,
// so neither an empty argument list nor "-" reads from the console.
#include "tool.h"

static int report(const char *path, const char *detail) {
  emit(2, "cat: ");
  emit(2, path);
  emit(2, ": ");
  return error(detail, 1);
}

static int copy_file(const char *path) {
  // Check the i386 stat64 mode before opening a device or FIFO.
  u32 st[24];
  if (call(195, PTR(path), PTR(st), 0) < 0) return report(path, "cannot stat file\n");
  if ((st[4] & 0170000) != 0100000) return report(path, "regular file required\n");
  int fd = call(5, PTR(path), 0x8000, 0); // O_RDONLY | O_LARGEFILE
  if (fd < 0) return report(path, "cannot open file\n");

  unsigned char buf[512];
  int failed = 0;
  for (;;) {
    int n = call(3, fd, PTR(buf), sizeof buf);
    if (n == -4) continue; // EINTR
    if (n < 0) failed = report(path, "read failed\n");
    if (n <= 0) break;
    for (int pos = 0; pos < n;) {
      int written = call(4, 1, PTR(buf + pos), n - pos);
      if (written == -4) continue;
      if (written <= 0) {
        call(6, fd, 0, 0);
        return -1; // Stop on output failure, even if more inputs remain.
      }
      pos += written;
    }
  }
  if (call(6, fd, 0, 0) < 0) return report(path, "close failed\n");
  return failed;
}

int tool_main(int argc, char **argv) {
  if (argc < 2) return error("Usage: cat FILE...\n", 2);
  for (int i = 1; i < argc; ++i)
    if (!argv[i][0] || argv[i][0] == '-') return error("Usage: cat FILE...\n", 2);
  int status = 0;
  for (int i = 1; i < argc; ++i) {
    int rc = copy_file(argv[i]);
    if (rc < 0) return error("cat: write failed\n", 1);
    if (rc) status = 1;
  }
  return status;
}
