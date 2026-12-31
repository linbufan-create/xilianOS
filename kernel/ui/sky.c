// SPDX-License-Identifier: GPL-3.0-only
// Cyrene wallpaper. Draw once, then copy the cached sky under each window.
#include "pixels.h"
#include <string.h>

#ifndef XOS_FIXTURE_UNCACHED_SKY
#if defined(XOS_HOST_TEST) || defined(XOS_PC)
static uint8_t sky[FB_SIZE];
#else
#define sky (*(uint8_t (*)[FB_SIZE])(APP_BASE + UI_WIDE_BYTES))
#endif
static int ready;
#endif

void px_release(void) {
#ifndef XOS_FIXTURE_UNCACHED_SKY
  ready = 0;
#endif
}

static void star(int x, int y, unsigned c) {
  px_box(x-1,y,3,1,c);
  px_box(x,y-1,1,3,c);
  px_dot(x,y,WHITE);
}

// A single facet per side, indexed from the tip to the waterline.
static void petal(int offset, int height, int radius, int bend,
                  unsigned shade, unsigned light, unsigned edge) {
  for (int j = 0; j <= height; ++j) {
    int k = height-j;
    int curve = (4*j*k*32)/(height*height);
    int r = (radius*curve+16)/32;
    int x = (offset*k+height/2)/height + bend*curve/32;
    int y = 80-k;
    for (int side = -1; side <= 1; side += 2) {
      int mid = 116+side*x;
      px_box(mid-r,y,2*r+1,1,shade);
      if (r) px_box(side > 0 ? mid : mid-r,y,r+1,1,light);
      px_dot(mid+side*r,y,edge);
      px_dot(mid-side*r,y,edge);
      if (j < height*3/5) px_dot(mid,y,WHITE);
      if (!offset) break;
    }
  }
}

static void background(void) {
  // Bands from midnight blue to rose, reflected below the flower.
  static const uint8_t gradient[] = {
    NIGHT,NIGHT,PLUM,PLUM,IRIS,0x8e,0xaf,0xd3,0xf6,0xfa,
    0xb3,0x8e,IRIS,PLUM,NIGHT
  };
  px_box(0,0,160,120,NIGHT);
  for (unsigned i = 0; i < sizeof gradient; ++i) {
    int top = 10+i*7;
    px_box(0,top,160,7,gradient[i]);
    if (!i || i == 10) continue;
    for (int x = 0; x < FB_WIDTH; x += 2) {
      px_dot(x,top,gradient[i-1]);
      px_dot(x+1,top-1,gradient[i]);
    }
  }
  static const uint8_t sparks[][2] = {
    {3,39},{11,17},{29,19},{52,15},{75,20},{79,45},{94,35},{150,24},
    {107,19},{131,26},{142,43},{156,53},{89,28},{148,33},{125,47}
  };
  for (unsigned i = 0; i < sizeof sparks/sizeof *sparks; ++i)
    px_dot(sparks[i][0],sparks[i][1],i & 1 ? BLUSH : AQUA);
  star(82,30,BLUSH);
  star(100,23,AQUA);
  star(133,39,PETAL);
  star(152,18,ROSE);
  star(93,48,WHITE);
  star(145,54,AQUA);
  // Slender moon behind the petals.
  for (int y = -22; y <= 22; ++y) {
    for (int x = 0; x <= 22; ++x) {
      int r = x*x+y*y;
      if (r <= 484 && r >= 444) {
        px_dot(116+x,56+y,PETAL);
        px_dot(116-x,56+y,PETAL);
      }
    }
  }
  // Distant banks and bright flecks on the lake.
  for (int x = 0; x < 45; ++x) {
    int h = (45-x)/3 + (x%13 < 7 ? x%13 : 13-x%13);
    px_box(159-x,80-h,1,h,0x8e);
    px_box(66+x,80-h/2,1,h/2,IRIS);
    px_box(159-x,80-h/3,1,h/3,PLUM);
  }
  for (int y = 0; y < 23; ++y) {
    int r = (23-y)/2 + (y*13)%6;
    int x = 115+(y*7)%5;
    if (y%4 != 2) px_box(x-r,81+y,2*r,1,y%3 ? BLUSH : ROSE);
    if (y%3) px_box(x-r/2,81+y,r,1,PETAL);
    if (y%2) {
      px_box(76+(y*7)%19,81+y,4+y%5,1,HAZE);
      px_box(131+(y*11)%24,81+y,3+y%7,1,0xb3);
    }
  }
  px_box(86,83,60,1,BLUSH);
  px_box(96,85,42,1,PETAL);
  px_box(80,92,22,1,AQUA);
  px_box(129,91,19,1,BLUSH);
  star(101,89,WHITE);
  star(138,98,AQUA);
  // Back, outer, inner and center petals, then a pair of folded leaves.
  petal(23,32,6,1,0x8a,ROSE,PETAL);
  petal(35,16,7,3,0xa6,0xd2,BLUSH);
  petal(14,31,7,1,0xce,BLUSH,WHITE);
  petal(0,38,9,0,ROSE,PETAL,WHITE);
  petal(22,13,5,-2,0xc9,ROSE,PETAL);
  petal(0,15,5,0,BLUSH,GOLD,WHITE);
  star(116,59,GOLD);
  star(90,68,WHITE);
  star(139,72,PETAL);
  // The hovering pink butterfly is an original 15x11 sprite.
  static const char wings[][16] = {
    "**           **", "*o**       **o*", " *oo* . . *oo* ",
    " *o++* . *++o* ", "  *++**.**++*  ", "   **+*.*+**   ",
    "    **...**    ", "   *o+*.*+o*   ", "  *o** . **o*  ",
    "  **   .   **  ", " *           * "
  };
  for (int y = 0; y < 11; ++y) {
    for (int x = 0; x < 15; ++x) {
      char p = wings[y][x];
      if (p != ' ') px_dot(109+x,22+y,p == '.' ? GOLD : p == 'o' ? WHITE : p == '+' ? ROSE : BLUSH);
    }
  }
  star(116,38,GOLD);
}

void px_sky(void) {
#ifdef XOS_FIXTURE_UNCACHED_SKY
  background();
#else
  if (!ready) {
    background();
    memcpy(sky,canvas,sizeof sky);
    ready = 1;
  } else memcpy(canvas,sky,sizeof sky);
#endif
}
