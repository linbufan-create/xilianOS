// SPDX-License-Identifier: GPL-3.0-only
// Use the toolchain's own Linux startup, TLS installation and system calls.
// The compact core does not implement the locks used by buffered stdio.
#include <stdlib.h>
#include <unistd.h>

static _Thread_local volatile int initialized = 42;
static _Thread_local volatile int empty;

int main(void) {
  static const char msg[] = "i386 musl TLS OK\n";
  if (initialized != 42 || empty != 0) _Exit(1);
  empty = initialized++;
  if (empty != 42 || initialized != 43) _Exit(2);
  if (write(STDOUT_FILENO, msg, sizeof msg - 1) != sizeof msg - 1) _Exit(3);
  _Exit(0);
}
