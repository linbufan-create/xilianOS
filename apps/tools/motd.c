// SPDX-License-Identifier: GPL-3.0-only
// Linux i386 example: read the sibling file supplied by motd-data.
// Use the launch path so a private pacman root works from any directory.
#include "tool.h"

int tool_main(int argc, char **argv) {
  const char *name = "motd.txt";
#ifdef MOTD_NEWS
  if (argc == 2 && option(argv[1], 'n')) name = "news.txt";
  else if (argc != 1) return error("Usage: motd [-n]\n", 2);
#else
  if (argc != 1) return error("Usage: motd\n", 2);
#endif
  char path[96], buf[128];
  unsigned dir = 0;
  for (unsigned i = 0; argv[0][i]; ++i)
    if (argv[0][i] == '/') dir = i + 1;
  if (dir + sizeof "motd.txt" > sizeof path) return error("motd: path too long\n", 1);
  for (unsigned i = 0; i < dir; ++i) path[i] = argv[0][i];
  for (unsigned i = 0; i < sizeof "motd.txt"; ++i) path[dir+i] = name[i];
  int fd = call(5, PTR(path), 0, 0);
  if (fd < 0) return error("motd: cannot open message\n", 1);
  for (;;) {
    int n = call(3, fd, PTR(buf), sizeof buf);
    if (n == -4) continue;
    if (n <= 0) {
      int rc = call(6, fd, 0, 0);
      if (n || rc) return error("motd: read failed\n", 1);
      return 0;
    }
    for (int i = 0; i < n;) {
      int written = call(4, 1, PTR(buf + i), n-i);
      if (written == -4) continue;
      if (written <= 0) {
        call(6, fd, 0, 0);
        return 1;
      }
      i += written;
    }
  }
}
