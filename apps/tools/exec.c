// SPDX-License-Identifier: GPL-3.0-only
// Replace this guest with a RAMFS executable. Pass the original environment.
#include "tool.h"

int tool_main(int argc, char **argv) {
  if (argc < 2) return error("Usage: exec PATH [ARG ...]\n", 2);
  int rc = call(11, PTR(argv[1]), PTR(argv+1), PTR(argv+argc+1));
  if (rc == -2) return error("exec: not found\n", 127);
  if (rc == -38) return error("exec: syscall unavailable\n", 126);
  return error("exec: cannot execute\n", 126);
}
