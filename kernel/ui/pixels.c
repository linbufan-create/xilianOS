// SPDX-License-Identifier: GPL-3.0-only
// Clipped RGB332 drawing. The canvas is private until a completed frame is sent.
#include "pixels.h"
#include <string.h>

_Static_assert(FB_SIZE <= sizeof canvas, "shared desktop canvas");
#if defined(XOS_HOST_TEST) || defined(XOS_PC)
uint8_t canvas[UI_WIDE_BYTES];
#endif

void px_box(int x, int y, int w, int h, unsigned c) {
  if (x < 0) { w += x; x = 0; }
  if (y < 0) { h += y; y = 0; }
  if (x >= FB_WIDTH || y >= FB_HEIGHT || w <= 0 || h <= 0) return;
  if (w > FB_WIDTH - x) w = FB_WIDTH - x;
  if (h > FB_HEIGHT - y) h = FB_HEIGHT - y;
  while (h-- > 0) {
    memset(canvas + y * FB_WIDTH + x, c, w);
    ++y;
  }
}

void px_dot(int x, int y, unsigned c) {
  if ((unsigned)x < FB_WIDTH && (unsigned)y < FB_HEIGHT) canvas[y * FB_WIDTH + x] = c;
}

const uint8_t px_glyphs[95][5] = {
  {0,0,0,0,0},{0,0,95,0,0},{0,7,0,7,0},{20,127,20,127,20},
  {36,42,127,42,18},{35,19,8,100,98},{54,73,85,34,80},{0,0,7,0,0},
  {0,28,34,65,0},{0,65,34,28,0},{20,8,62,8,20},{8,8,62,8,8},
  {0,64,48,0,0},{8,8,8,8,8},{0,96,96,0,0},{64,48,8,6,1},
  // 0..9
  {62,81,73,69,62},{0,66,127,64,0},{98,81,73,73,70},{34,65,73,73,54},
  {24,20,18,127,16},{47,73,73,73,49},{62,73,73,73,48},{1,97,17,9,7},
  {54,73,73,73,54},{6,73,73,73,62},
  {0,54,54,0,0},{0,64,54,0,0},{8,20,34,65,0},{20,20,20,20,20},
  {0,65,34,20,8},{2,1,81,9,6},{62,65,93,85,94},
  // A..Z
  {126,9,9,9,126},{127,73,73,73,54},{62,65,65,65,34},{127,65,65,34,28},
  {127,73,73,73,65},{127,9,9,9,1},{62,65,73,73,122},{127,8,8,8,127},
  {0,65,127,65,0},{32,64,65,63,1},{127,8,20,34,65},{127,64,64,64,64},
  {127,2,12,2,127},{127,4,8,16,127},{62,65,65,65,62},{127,9,9,9,6},
  {62,65,81,33,94},{127,9,25,41,70},{38,73,73,73,50},{1,1,127,1,1},
  {63,64,64,64,63},{31,32,64,32,31},{63,64,56,64,63},{99,20,8,20,99},
  {3,4,120,4,3},{97,81,73,69,67},
  {0,127,65,65,0},{1,6,8,48,64},{0,65,65,127,0},{4,2,1,2,4},
  {64,64,64,64,64},{0,1,2,0,0},
  // a..z
  {32,84,84,84,120},{127,68,68,68,56},{56,68,68,68,40},{56,68,68,68,127},
  {56,84,84,84,24},{8,126,9,1,2},{12,82,82,82,62},{127,4,4,4,120},
  {0,68,125,64,0},{32,64,68,61,0},{127,16,40,68,0},{0,65,127,64,0},
  {124,4,120,4,120},{124,4,4,4,120},{56,68,68,68,56},{126,18,18,18,12},
  {12,18,18,18,126},{124,8,4,4,8},{72,84,84,84,36},{4,63,68,64,32},
  {60,64,64,64,124},{28,32,64,32,28},{60,64,56,64,60},{68,40,16,40,68},
  {14,80,80,80,62},{68,100,84,76,68},
  {0,8,54,65,0},{0,0,127,0,0},{0,65,54,8,0},{8,4,8,16,8}
};

void px_text(int x, int y, unsigned c, const char *s, unsigned limit) {
  while (*s && limit-- && x < FB_WIDTH) {
    unsigned ch = (unsigned char)*s++;
    if (ch < 32 || ch > 126) ch = '?';
    const uint8_t *g = px_glyphs[ch-32];
    for (int i = 0; i < 5; ++i) {
      unsigned bits = g[i];
      for (int j = 0; bits; ++j, bits >>= 1)
        if (bits & 1) px_dot(x+i,y+j,c);
    }
    x += 6;
  }
}

// Eight columns, top to bottom. Folder, paper, chip, terminal, spark.
void px_icon(int x, int y, unsigned c, unsigned id) {
  static const uint8_t rows[][8] = {
    {0x70,0x48,0x7e,0x42,0x7e,0x7e,0x7e,0x00},
    {0x7c,0x76,0x7e,0x42,0x7e,0x46,0x7e,0x00},
    {0x24,0x7e,0xa5,0x5a,0x5a,0xa5,0x7e,0x24},
    {0x00,0x40,0x20,0x10,0x20,0x4e,0x00,0x00},
    {0x10,0x10,0x38,0xfe,0x38,0x10,0x10,0x00}
  };
  if (id >= sizeof rows / sizeof *rows) return;
  for (int j = 0; j < 8; ++j) {
    unsigned bits = rows[id][j];
    for (int i = 0; i < 8; ++i, bits <<= 1)
      if (bits & 128) px_dot(x+i,y+j,c);
  }
}
