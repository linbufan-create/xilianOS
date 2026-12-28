// SPDX-License-Identifier: GPL-3.0-only
// Build as a static Linux i386 PIE with apps/pie_start.s. Volatile slots
// force real pointer loads even when all initializers are visible to Clang.
#include "tools/tool.h"

static u32 data[] = {17, 42};
static u32 *volatile value = &data[1];
static u32 increment(u32 n) { return n + 1; }
static u32 twice(u32 n) { return n * 2; }
typedef u32 (*operation)(u32);
static operation volatile table[] = {increment, twice};

int tool_main(int argc, char **argv) {
  if (argc != 1 || !argv[0] || argv[1]) return 11;
  if (value != &data[1] || table[0] != increment || table[1] != twice) return 12;
  if (*value != 42 || table[1](table[0](*value)) != 86) return 13;
  // A second launch must restore the original slots and their addends.
  *value = 0;
  value = data;
  table[1] = increment;
  out("i386 relative PIE OK\n");
  return 0;
}
