// SPDX-License-Identifier: GPL-3.0-only
// Print an LF-delimited prefix of one regular file without adding a newline.
#include "tool.h"

static int parse_lines(const char *text, u32 *lines) {
  if (!*text) return 0;
  u32 value = 0;
  while (*text) {
    u32 digit = *text++ - '0';
    if (digit > 9 || value > ~0u / 10 || (value == ~0u / 10 && digit > ~0u % 10))
      return 0;
    value = value * 10 + digit;
  }
  *lines = value;
  return 1;
}

static int prefix(int fd, u32 lines) {
  unsigned char buf[512];
  while (lines) {
    int n = call(3, fd, PTR(buf), sizeof buf);
    if (n == -4) continue; // EINTR
    if (n < 0) return error("head: read failed\n", 1);
    if (!n) break;
    int end = 0;
    while (end < n && lines) {
      if (buf[end++] == '\n') --lines;
    }
    int sent = 0;
    while (sent < end) {
      int rc = call(4, 1, PTR(buf + sent), end - sent);
      if (rc == -4) continue;
      if (rc <= 0) return error("head: write failed\n", 1);
      sent += rc;
    }
  }
  return 0;
}

int tool_main(int argc, char **argv) {
  u32 lines = 10;
  if ((argc != 2 && (argc != 4 || !option(argv[1], 'n') || !parse_lines(argv[2], &lines))) ||
      !argv[argc-1][0] || argv[argc-1][0] == '-')
    return error("Usage: head [-n COUNT] FILE\n", 2);

  const char *path = argv[argc-1];
  // stat64 before open avoids waiting on consoles or named pipes.
  u32 st[24];
  if (call(195, PTR(path), PTR(st), 0) < 0) return error("head: cannot stat file\n", 1);
  if ((st[4] & 0170000) != 0100000) return error("head: regular file required\n", 1);
  int fd = call(5, PTR(path), 0x8000, 0); // O_RDONLY | O_LARGEFILE
  if (fd < 0) return error("head: cannot open file\n", 1);
  int rc = prefix(fd, lines);
  if (call(6, fd, 0, 0) < 0 && !rc) return error("head: close failed\n", 1);
  return rc;
}
