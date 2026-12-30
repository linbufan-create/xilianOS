// SPDX-License-Identifier: GPL-3.0-only
// Read-only PC CMOS clock. UTC, seconds resolution, 1970-2069 window.
#include "tn20.h"
#include <string.h>

static unsigned cmos(unsigned index) {
  tn20_out(0x70, index);
  return tn20_in(0x71);
}

static int sample(uint8_t *p) {
  static const uint8_t regs[] = {0, 2, 4, 7, 8, 9, 11};
  if (cmos(10) & 128) return 0;
  for (unsigned i = 0; i < sizeof regs; ++i) p[i] = cmos(regs[i]);
  return !(cmos(10) & 128) && !(p[6] & 128);
}

static unsigned month_days(unsigned y, unsigned m) {
  static const uint8_t lengths[] = {31,28,31,30,31,30,31,31,30,31,30,31};
  return lengths[m - 1] + (m == 2 && !(y % 4));
}

int pc_epoch(uint32_t *seconds) {
  uint8_t a[7], b[7];
  for (unsigned retry = 0; retry < 1024; ++retry) {
    if (!sample(a) || !sample(b) || memcmp(a, b, sizeof a)) continue;
    unsigned pm = a[2] & 128;
    a[2] &= 127;
    if (!(a[6] & 4)) {
      for (unsigned i = 0; i < 6; ++i) {
        if ((a[i] & 15) > 9 || a[i] > 0x99) return -5;
        a[i] = (a[i] >> 4) * 10 + (a[i] & 15);
      }
    }
    if (!(a[6] & 2)) {
      if (!a[2] || a[2] > 12) return -5;
      a[2] = a[2] % 12 + (pm ? 12 : 0);
    } else if (pm) return -5;
    unsigned year = a[5] + (a[5] >= 70 ? 1900 : 2000);
    if (a[0] > 59 || a[1] > 59 || a[2] > 23 || a[5] > 99 ||
        !a[4] || a[4] > 12 || !a[3] || a[3] > month_days(year, a[4])) return -5;
    unsigned days = a[3] - 1;
    for (unsigned y = 1970; y < year; ++y) days += 365 + !(y % 4);
    for (unsigned m = 1; m < a[4]; ++m) days += month_days(year, m);
    *seconds = days * 86400 + a[2] * 3600 + a[1] * 60 + a[0];
    return 0;
  }
  return -5;
}
