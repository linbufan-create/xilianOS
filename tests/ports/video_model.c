// SPDX-License-Identifier: GPL-3.0-only
// Behavioral I/O test double. Model the visible 30 rows, not the RTL ring.
#include "tn20.h"
#include <assert.h>
#include <string.h>

static unsigned revision, x, y, start, low, active, full, direct, busy;
static uint8_t attr, ch[30][80], color[30][80], vram[19200];
unsigned serial_bytes, video_bytes, cursor_on;
int stalled, no_sample;

void set_board(unsigned version) {
  revision = version;
  x = y = start = low = active = full = direct = busy = 0;
  serial_bytes = video_bytes = stalled = no_sample = 0;
  cursor_on = 1;
  attr = 7;
  memset(vram, 0xee, sizeof vram);
}

void tn20_putc(char c) { (void)c; ++serial_bytes; }
uint8_t tn20_in(uint16_t port) {
  if (!revision) return 255;
  if (port == 0x3d0) return 0xb0 | full * 2 | active;
  if (revision == 1) return 255;
  switch (port) {
    case 0x3d2: return 0xc2;
    case 0x3d3: return x;
    case 0x3d4: return y;
    case 0x3d8:
      if (stalled || busy) { if (busy) --busy; return direct | 4; }
      return direct | cursor_on * 2 | (no_sample ? 0 : 8);
    case 0x3d9: return ch[y][x];
    case 0x3da: return color[y][x];
    case 0x3db: return vram[start];
    default: assert(0); return 255;
  }
}

void tn20_out(uint16_t port, uint8_t data) {
  assert(revision);
  if (revision == 1) assert(port == 0x3d0 || port == 0x3d1);
  switch (port) {
    case 0x3d0:
      switch (data) {
        case 0: active = 0; break;
        case 1: assert(full); active = 1; break;
        case 2: start = 0; break;
        case 3: case 4: case 5:
          if (data != 3) {
            direct = data == 4; attr = 7; cursor_on = 1; active = 0;
          }
          x = y = 0;
          memset(ch, ' ', sizeof ch);
          memset(color, attr, sizeof color);
          busy = 3;
          break;
        case 6: case 7: cursor_on = data - 6; break;
        case 8:
          memmove(ch, ch[1], 29 * 80);
          memmove(color, color[1], 29 * 80);
          x = 0;
          y = 29;
          memset(ch[y], ' ', 80);
          memset(color[y], attr, 80);
          busy = 2;
          break;
        default: assert(0);
      }
      break;
    case 0x3d1:
      ++video_bytes;
      vram[start++] = data;
      if (start == sizeof vram) { start = 0; full = 1; }
      break;
    case 0x3d2:
      assert(direct && !busy && data >= 32 && data <= 126);
      ch[y][x] = data;
      color[y][x] = attr;
      if (x < 79) ++x;
      break;
    case 0x3d3: assert(direct && !busy && data < 80); x = data; break;
    case 0x3d4: assert(direct && !busy && data < 30); y = data; break;
    case 0x3d5: assert(direct && !busy); attr = data; break;
    case 0x3d6: low = data; break;
    case 0x3d7:
      start = data * 256 + low;
      assert(full && start < sizeof vram);
      break;
    default: assert(0);
  }
}
