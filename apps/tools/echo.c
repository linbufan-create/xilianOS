// SPDX-License-Identifier: GPL-3.0-only
// Only the first argument can suppress the trailing line feed.
#include "tool.h"

int tool_main(int argc, char **argv) {
  int quiet = argc > 1 && option(argv[1], 'n');
  for (int i = 1 + quiet; i < argc; ++i) {
    if (i > 1 + quiet) out(" ");
    out(argv[i]);
  }
  if (!quiet) out("\n");
  return 0;
}
