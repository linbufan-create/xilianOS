// SPDX-License-Identifier: GPL-3.0-only
// A single path and a numeric mode. Validate the entire command before
// changing permissions, even on kernels where chmod is unavailable.
#include "tool.h"

static int parse_mode(const char *s) {
  unsigned value = 0, n = 0;
  while (s[n]) {
    if (n == 4 || s[n] < '0' || s[n] > '7') return -1;
    value = value * 8 + (s[n++] - '0');
  }
  if (n != 3 && !(n == 4 && s[0] == '0')) return -1;
  return (int)value;
}

int tool_main(int argc, char **argv) {
  int mode = argc == 3 ? parse_mode(argv[1]) : -1;
  if (mode < 0 || !argv[2][0] || argv[2][0] == '-')
    return error("Usage: chmod MODE FILE\n", 2);
  int rc = call(15, PTR(argv[2]), (unsigned)mode, 0);
  if (rc == -38) return error("chmod: not supported by this kernel\n", 1);
  if (rc) return error("chmod: cannot change mode\n", 1);
  return 0;
}
