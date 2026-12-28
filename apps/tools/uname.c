// SPDX-License-Identifier: GPL-3.0-only
// Print fields from the Linux newuname record, without a compiled-in OS name.
#include "tool.h"

int tool_main(int argc, char **argv) {
  unsigned first = 0, last = 0;
  if (argc != 1) {
    if (argc == 2 && option(argv[1], 'a')) last = 4;
    else if (argc == 2 && option(argv[1], 'm')) first = last = 4;
    else if (argc == 2 && option(argv[1], 'r')) first = last = 2;
    else return error("Usage: uname [-a|-m|-r]\n", 2);
  }
  char fields[6][65];
  if (call(122, PTR(fields), 0, 0) < 0) return error("uname: query failed\n", 1);
  for (unsigned i = first; i <= last; ++i) {
    if (i != first) out(" ");
    fields[i][64] = 0;
    out(fields[i]);
  }
  out("\n");
  return 0;
}
