// SPDX-License-Identifier: GPL-3.0-only
// One bounded producer followed by a consumer. The kernel runs child first.
// No shell expansion, background jobs, implicit PATH search or concurrent I/O.
#include "tool.h"

static int redirect(int *p, int dest) {
  if (call(63, p[dest], dest, 0) != dest) return -1;
  call(6, p[0], 0, 0);
  call(6, p[1], 0, 0);
  return 0;
}

static int execute(char **argv, char **env) {
  int rc = call(11, PTR(*argv), PTR(argv), PTR(env));
  return error("pipeline: cannot execute\n", rc == -2 ? 127 : 126);
}

int tool_main(int argc, char **argv) {
  int mid = 0, p[2], status;
  for (int i = 1; i < argc; ++i) {
    if (argv[i][0] == '|' && !argv[i][1]) {
      if (mid) return error("pipeline: only two programs supported\n", 2);
      mid = i;
    }
  }
  if (mid < 2 || mid + 1 >= argc) return error("Usage: pipeline PATH [ARG ...] | PATH [ARG ...]\n", 2);
  argv[mid] = 0;
  if (call(331, PTR(p), 0x80000, 0) || p[0] < 2)
    return error("pipeline: pipe failed\n", 125);
  int pid = call(2, 0, 0, 0);
  if (pid < 0) return error("pipeline: fork failed\n", 125);
  if (!pid) {
    if (redirect(p, 1)) return error("pipeline: stdout failed\n", 125);
    return execute(argv + 1, argv + argc + 1);
  }
  if (redirect(p, 0)) return error("pipeline: stdin failed\n", 125);
  if (call(7, pid, PTR(&status), 0) != pid || (status & 127))
    return error("pipeline: wait failed\n", 125);
  // Do not feed a consumer partial output after producer failure.
  if (status) return (unsigned)status >> 8;
  return execute(argv + mid + 1, argv + argc + 1);
}
