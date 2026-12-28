// SPDX-License-Identifier: GPL-3.0-only
// Behavioral I/O test double. Model the visible 30 rows, not the RTL ring.
#include "tn20.h"
#include <assert.h>
#include <string.h>

static unsigned revision, x, y, start, low, active, full, direct, busy;
static uint8_t attr, ch[30][80], color[30][80], vram[19200];
unsigned serial_bytes, video_bytes, cursor_on;
uint8_t wide_frame[28800];
static unsigned wide_on, wide_full, wide_pos, wide_low;
int stalled, no_sample;

void set_board(unsigned version) {
  revision = version;
  wide_on = wide_full = wide_pos = wide_low = 0;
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
    case 0x3dc: return revision == 3 ? 0xd2 : 0xff;
    case 0x3dd: return revision == 3 ? 0xe0 | wide_full * 2 | wide_on : 0xff;
    default: assert(0); return 255;
  }
}

void tn20_out(uint16_t port, uint8_t data) {
  assert(revision);
  if (revision == 1) assert(port == 0x3d0 || port == 0x3d1);
  switch (port) {
    case 0x3dd:
      assert(revision == 3);
      if (data < 2) { assert(!data || wide_full); wide_on = data; }
      else if (data == 2) wide_pos = 0;
      else {
        assert(wide_full && data >= 128);
        wide_pos = (data - 128) * 256 + wide_low;
        assert(wide_pos < sizeof wide_frame);
      }
      break;
    case 0x3de:
      assert(revision == 3);
      ++video_bytes;
      wide_frame[wide_pos++] = data;
      if (wide_pos == sizeof wide_frame) { wide_pos = 0; wide_full = 1; }
      break;
    case 0x3df: assert(revision == 3); wide_low = data; break;
    case 0x3d0:
      if (data < 2 || data == 4 || data == 5) wide_on = 0;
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
