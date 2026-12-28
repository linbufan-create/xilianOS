// SPDX-License-Identifier: GPL-3.0-only
// Child executes first. -s lets the consumer start on a full pipe.
// No shell expansion, background jobs, implicit PATH search or job control.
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
  int start = argc > 1 && argv[1][0] == '-' && argv[1][1] == 's' && !argv[1][2] ? 2 : 1;
  for (int i = start; i < argc; ++i) {
    if (argv[i][0] == '|' && !argv[i][1]) {
      if (mid) return error("pipeline: only two programs supported\n", 2);
      mid = i;
    }
  }
  if (mid <= start || mid + 1 >= argc) return error("Usage: pipeline [-s] PATH [ARG ...] | PATH [ARG ...]\n", 2);
  // Early pipe kernels cannot resume a writer. Refuse streaming before
  // starting either program so the consumer cannot accept a truncated file.
  if (start == 2 && call(158, 0, 0, 0))
    return error("pipeline: streaming unavailable\n", 125);
  argv[mid] = 0;
  if (call(331, PTR(p), 0x80000, 0) || p[0] < 2)
    return error("pipeline: pipe failed\n", 125);
  int pid = call(2, 0, 0, 0);
  if (pid < 0) return error("pipeline: fork failed\n", 125);
  if (!pid) {
    if (redirect(p, 1)) return error("pipeline: stdout failed\n", 125);
    return execute(argv + start, argv + argc + 1);
  }
  if (redirect(p, 0)) return error("pipeline: stdin failed\n", 125);
  // Streaming exposes partial output by design. Return the consumer status.
  if (start == 2) return execute(argv + mid + 1, argv + argc + 1);
  if (call(7, pid, PTR(&status), 0) != pid || (status & 127))
    return error("pipeline: wait failed\n", 125);
  // Do not feed a consumer partial output after producer failure.
  if (status) return (unsigned)status >> 8;
  return execute(argv + mid + 1, argv + argc + 1);
}
