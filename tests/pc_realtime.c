// SPDX-License-Identifier: GPL-3.0-only
// QEMU starts the PC RTC at 2024-02-29 12:34:56 UTC (VM time).
#include "syscall.h"
#include <stdio.h>

static int call(int nr, unsigned a, void *b) {
  return xos_call(NULL, nr, a, (unsigned)b, 0);
}

int main(void) {
  unsigned stamp, tv[2] = {0,1}, tz[2] = {1,1}, ts[2] = {0,1}, wide[4] = {0,1,1,1};
  int now = call(13, (unsigned)&stamp, NULL);
  if (now < 1709210096 || now > 1709210216 || stamp != (unsigned)now) return 1;
  if (call(78, (unsigned)tv, tz) || tv[0] < stamp || tv[0] > stamp + 2 ||
      tv[1] || tz[0] || tz[1]) return 2;
  if (call(265, 0, ts) || ts[0] < stamp || ts[0] > stamp + 2 || ts[1]) return 3;
  if (call(403, 0, wide) || wide[0] < stamp || wide[0] > stamp + 2 ||
      wide[1] || wide[2] || wide[3]) return 4;
  if (call(265, 1, ts) != -22 || call(265, 0, NULL) != -14 ||
      call(13, 1, NULL) != -14 || call(403, 0, (void *)-1) != -14) return 5;
  tv[0] = 7;
  if (call(78, (unsigned)tv, (void *)1) != -14 || tv[0] != 7) return 6;
  puts("RTC realtime OK");
  return 0;
}
