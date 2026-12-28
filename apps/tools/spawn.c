// SPDX-License-Identifier: GPL-3.0-only
// Run one executable as a child. Report its normal exit status to the shell.
#include "tool.h"

int tool_main(int argc, char **argv) {
  if (argc < 2) return error("Usage: spawn PATH [ARG ...]\n", 2);
  int pid = call(2, 0, 0, 0);
  if (pid < 0) return error("spawn: fork failed\n", 125);
  if (!pid) {
    int rc = call(11, PTR(argv[1]), PTR(argv+1), PTR(argv+argc+1));
    return error("spawn: cannot execute\n", rc == -2 ? 127 : 126);
  }
  int status;
  if (call(7, pid, PTR(&status), 0) != pid || (status & 127))
    return error("spawn: wait failed\n", 125);
  out("child exit ");
  number((unsigned)status >> 8);
  out("\n");
  return (unsigned)status >> 8;
}
