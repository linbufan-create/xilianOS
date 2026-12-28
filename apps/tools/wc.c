// SPDX-License-Identifier: GPL-3.0-only
// Count LF, ASCII-whitespace-delimited words and bytes in one regular file.
#include "tool.h"

static int count(int fd, u32 *lines, u32 *words, u32 *bytes) {
  unsigned char buf[512];
  int inside = 0;
  for (;;) {
    int n = call(3, fd, PTR(buf), sizeof buf);
    if (n == -4) continue;
    if (n <= 0) return n;
    if ((unsigned)n > ~*bytes) return -75; // EOVERFLOW
    *bytes += n;
    for (int i = 0; i < n; ++i) {
      unsigned ch = buf[i];
      if (ch == '\n') ++*lines;
      if (ch == ' ' || (ch >= 9 && ch <= 13)) inside = 0;
      else if (!inside) {
        ++*words;
        inside = 1;
      }
    }
  }
}

int tool_main(int argc, char **argv) {
  int lines_only = argc == 3 && option(argv[1], 'l');
  int words_only = argc == 3 && option(argv[1], 'w');
  int bytes_only = argc == 3 && option(argv[1], 'c');
  if ((argc != 2 && !lines_only && !words_only && !bytes_only) || argv[argc-1][0] == '-')
    return error("Usage: wc [-l|-w|-c] FILE\n", 2);
  const char *path = argv[argc-1];
  // Check stat64 before opening anything, including relative paths under /dev.
  u32 st[24];
  if (call(195, PTR(path), PTR(st), 0) < 0) return error("wc: cannot stat file\n", 1);
  if ((st[4] & 0170000) != 0100000) return error("wc: regular file required\n", 1);
  int fd = call(5, PTR(path), 0x8000, 0); // O_RDONLY | O_LARGEFILE
  if (fd < 0) return error("wc: cannot open file\n", 1);
  u32 lines = 0, words = 0, bytes = 0;
  int rc = count(fd, &lines, &words, &bytes);
  if (call(6, fd, 0, 0) < 0) return error("wc: close failed\n", 1);
  if (rc == -75) return error("wc: file exceeds 32-bit count\n", 1);
  if (rc < 0) return error("wc: read failed\n", 1);
  if (argc == 2 || lines_only) { number(lines); out(" "); }
  if (argc == 2 || words_only) { number(words); out(" "); }
  if (argc == 2 || bytes_only) { number(bytes); out(" "); }
  out(path);
  out("\n");
  return 0;
}
