// SPDX-License-Identifier: GPL-3.0-only
// A 5x7 cell. Each byte is one column with the top pixel in bit 0.
#ifndef XOS_PIXELS_H
#define XOS_PIXELS_H
#include "../video.h"
enum {
  NIGHT = 0x25, INK = 0x21, PLUM = 0x46, BLUE = 0x2a, IRIS = 0x6a,
  HAZE = 0xb7, PETAL = 0xfb, ROSE = 0xf2, BLUSH = 0xf7, GOLD = 0xfe,
  AQUA = 0x9f, WHITE = 0xff, MINT = 0x9e
};
void px_box(int x, int y, int width, int height, unsigned c);
void px_dot(int x, int y, unsigned c);
void px_text(int x, int y, unsigned c, const char *s, unsigned limit);
void px_icon(int x, int y, unsigned c, unsigned id);
void px_sky(void);
extern const uint8_t px_glyphs[95][5];
extern uint8_t canvas[FB_SIZE];
#endif
