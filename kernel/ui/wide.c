// SPDX-License-Identifier: GPL-3.0-only
// Optional 1080p desktop. Each byte paints two adjacent six-pixel squares.
// Keep the C2 framebuffer and the application's /dev/fb0 shadow independent.
#include "ui.h"
#include "pixels.h"
#include "tn20.h"
#include <string.h>

enum { WIDTH = 320, HEIGHT = 180, STRIDE = WIDTH/2, CONTROL = 0x3dd, DATA, SEEK_LOW };
enum { DARK, PANEL, RIM, HILL, VIOLET, LILAC, MIST, PINK, CORAL, PEACH,
       SUN, JADE, SKY, ICE, PAPER, SNOW };
static uint8_t frame[HEIGHT*STRIDE];

static void dot(int x, int y, unsigned c) {
  if ((unsigned)x >= WIDTH || (unsigned)y >= HEIGHT) return;
  uint8_t *p = frame + y*STRIDE + x/2;
  *p = x&1 ? (*p & 0xf0) | c : (*p & 15) | (c<<4);
}

static void box(int x, int y, int w, int h, unsigned c) {
  if (x < 0) { w += x; x = 0; }
  if (y < 0) { h += y; y = 0; }
  if (x+w > WIDTH) w = WIDTH-x;
  if (y+h > HEIGHT) h = HEIGHT-y;
  if (w <= 0 || h <= 0) return;
  while (h-- > 0) {
    if (x&1) dot(x,y,c);
    if ((x+w)&1) dot(x+w-1,y,c);
    memset(frame+y*STRIDE+(x+1)/2, c*17, (w-(x&1))/2);
    ++y;
  }
}

static void panel(int x, int y, int w, int h, unsigned c) {
  box(x+3,y,w-6,h,c);
  box(x+1,y+1,2,h-2,c);
  box(x+w-3,y+1,2,h-2,c);
  box(x,y+3,1,h-6,c);
  box(x+w-1,y+3,1,h-6,c);
}

static void label(int x, int y, unsigned c, const char *s, unsigned n, int scale) {
  while (n-- && *s) {
    unsigned ch = (uint8_t)*s++;
    const uint8_t *g = px_glyphs[ch >= 32 && ch <= 126 ? ch-32 : '?'-32];
    for (int i = 0; i < 5; i++) {
      for (unsigned b = g[i], j = 0; b; b >>= 1, ++j)
        if (b&1) box(x+i*scale,y+j*scale,scale,scale,c);
    }
    x += 6*scale;
  }
}

static void text(int x, int y, unsigned c, const char *s, unsigned n) {
  label(x,y,c,s,n,1);
}

static void star(int x, int y, unsigned c) {
  box(x-2,y,5,1,c);
  box(x,y-2,1,5,c);
}

static void butterfly(int x, int y, unsigned a, unsigned b) {
  static const uint8_t wing[] = {0x80,0xe0,0xf8,0x7c,0x7e,0x1f,7,0x1e,0x3e,0x38,0x20};
  for (int j = 0; j < 11; ++j) {
    // Shift a copy. Testing a variable bit emits BT on this compiler.
    unsigned bits = wing[j];
    for (int i = 0; bits; ++i, bits >>= 1) {
      if (!(bits & 1)) continue;
      unsigned c = j < 4 || i > 4 ? a : b;
      dot(x-i-1,y+j,c);
      dot(x+i+1,y+j,c);
    }
  }
  box(x,y+4,1,5,SUN);
  dot(x-1,y+2,SUN);
  dot(x+1,y+2,SUN);
}

// Draw long spans instead of running a per-pixel shader on the compact CPU.
static void landscape(void) {
  static const uint8_t sky[] = {HILL,VIOLET,LILAC,MIST,PINK,PEACH,SUN};
  for (unsigned j = 0; j < sizeof sky; ++j) {
    int y = 14 + j*13;
    box(0,y,WIDTH,13,sky[j]);
    if (j) for (int x = 0; x < WIDTH; x += 5) {
      int dy = (x*13+j*31)%7;
      box(x,y-3,5,dy,sky[j-1]);
    }
  }
  // The setting sun, contrails and a few bright stars.
  for (int y = -22, r = 0; y <= 22; ++y) {
    while (r*r+y*y < 484) ++r;
    while (r*r+y*y > 484) --r;
    box(227-r,70+y,2*r+1,1,SUN);
  }
  box(167,59,46,1,PINK);
  box(154,61,30,1,PINK);
  box(242,71,51,1,PEACH);
  box(197,76,40,1,PINK);
  for (int i = 0; i < 48; ++i)
    dot((i*71+5)%320,18+((i*i+5*i)%34),i%3 ? PAPER : SUN);
  star(175,35,SNOW);
  star(238,29,PINK);
  star(49,24,SUN);
  // A distant ridge, a nearer shore, and broken reflections on the lake.
  box(0,99,WIDTH,81,VIOLET);
  box(0,110,WIDTH,25,HILL);
  box(0,135,WIDTH,45,RIM);
  for (int x = 0; x < WIDTH; x += 2) {
    int distance = x < 227 ? 227-x : x-227;
    int crest = 95 - distance/5 - (x%46 < 23 ? x%46 : 46-x%46)/3;
    box(x,crest,2,99-crest,LILAC);
    int edge = 100 - distance/4 - ((x*7)%31)/6;
    if (distance > 20) box(x,edge,2,101-edge,HILL);
    if (distance > 44) box(x,edge+9,2,95-edge,RIM);
  }
  for (int i = 0; i < 110; ++i)
    box((i*97)%320,100+((i*i+17*i)%79),2+i%9,1,i%4 ? VIOLET : LILAC);
  for (int j = 0; j < 38; ++j) {
    int w = 4 + (j*19)%27;
    box(223+(j*37)%11-w/2,99+j,w,1,j%3 ? (j < 13 ? SUN : MIST) : CORAL);
  }
  // Blossom branch and shore silhouette.
  for (int i = 0; i < 53; ++i) {
    box(319-i,17+i/3,1,7-i/10,DARK);
  }
  for (int x = 0; x < 92; ++x) {
    int right = 115 + x/2 + (x > 48 ? (x-48)/2 : 0);
    int left = 132 + x/3 + (x > 32 ? (x-32)/2 : 0);
    box(319-x,right,1,HEIGHT-right,DARK);
    box(x,left,1,HEIGHT-left,DARK);
  }
  for (int j = 0; j < 20; ++j) {
    int x = 317-j*3, y = 20+j+(j*13)%9;
    box(x,y-7,1,9,RIM);
    box(x-3,y-2,7,4,HILL);
    box(x-2,y,4,3,j%3 ? CORAL : LILAC);
    dot(x-1,y,PINK);
    box(x,y+5+j%7,1,2,PINK);
    box(269+j*3,133-j+(j%3),3,3,j%3 ? VIOLET : CORAL);
  }
  butterfly(192,46,SNOW,CORAL);
  star(261,57,SNOW);
  star(244,111,SNOW);
  star(207,122,PINK);
}

static void app_icon(int x, int y, unsigned app) {
  if (!app) {
    box(x,y+2,5,3,PEACH);
    box(x,y+4,13,8,PEACH);
    box(x+1,y+5,12,7,SUN);
    box(x+2,y+5,10,1,SNOW);
  } else if (app == 1) {
    box(x+1,y+1,11,12,PAPER);
    box(x+1,y+1,11,3,CORAL);
    for (int j = 6; j < 12; j += 2) box(x+3,y+j,7,1,HILL);
  } else if (app == 2) {
    for (int i = 2; i <= 10; i += 4) {
      box(x+i,y,1,13,SKY);
      box(x,y+i,13,1,SKY);
    }
    box(x+1,y+1,11,11,JADE);
    box(x+3,y+3,7,7,RIM);
    box(x+4,y+4,5,5,SKY);
  } else {
    box(x,y+1,14,12,LILAC);
    box(x+1,y+3,12,9,DARK);
    for (int i = 0; i < 3; ++i) {
      dot(x+3+i,y+5+i,JADE);
      dot(x+3+i,y+9-i,JADE);
    }
    box(x+7,y+9,4,1,PAPER);
  }
}

static void dock(const struct desktop *d) {
  int x = 90;
  panel(84,146,152,29,DARK);
  panel(85,147,150,27,PANEL);
  for (unsigned i = 0; i < 4; ++i) {
    if (i == d->home) {
      panel(x,150,66,21,HILL);
      text(x+24,157,SNOW,ui_apps[i],6);
      box(x+29,172,8,1,PINK);
    }
    app_icon(x+5,154,i);
    x += i == d->home ? 68 : 24;
  }
}

static void welcome(void) {
  panel(21,43,139,81,DARK);
  panel(18,40,139,81,PANEL);
  panel(19,41,137,79,RIM);
  panel(20,42,135,77,PANEL);
  butterfly(38,57,PINK,CORAL);
  label(53,53,SNOW,"XilianOS",8,2);
  text(54,72,PINK,"Cyrene desktop",14);
  box(30,87,114,1,HILL);
  text(30,96,ICE,"< >",3);
  text(68,96,PAPER,"Select app",10);
  text(30,106,JADE,"Enter",5);
  text(68,106,PAPER,"Open",4);
}

// Keep label widths bounded even when the current directory path is long.
static void file_row(const struct desktop *d, unsigned i) {
  static const char *const labels[] = {"RAM workspace", "SD card", "Device nodes"};
  int volumes = d->page == VOLUMES;
  int selected = i == (volumes ? d->volume : d->index);
  int y = 45 + 12*(i%UI_ROWS);
  unsigned ink = selected ? DARK : PAPER;
  const char *name = volumes ? labels[i] : d->files[i].name;
  const char *type = volumes ? ui_volumes[i] : d->files[i].type == XOS_DT_DIR ? "DIR" :
                     d->files[i].type == XOS_DT_CHR ? "DEV" : "FILE";
  box(28,y,196,11,PANEL);
  if (selected) panel(28,y,196,11,PINK);
  text(33,y+2,selected ? HILL : JADE,type,4);
  text(67,y+2,ink,name,25);
}

static void footer(const struct desktop *d) {
  char n[11];
  box(28,119,196,12,PANEL);
  if (d->message) text(32,122,PEACH,d->message,31);
  else if (d->page == BROWSE && d->count) {
    ui_number(n,d->sizes[d->index]);
    text(32,122,ICE,n,10);
    text(95,122,LILAC,"bytes",5);
    ui_number(n,d->index+1);
    text(181,122,PINK,n,2);
    text(195,122,LILAC,"/",1);
    ui_number(n,d->count);
    text(205,122,PINK,n,2);
  } else text(32,122,ICE,"Enter  Browse read-only",23);
}

static void window(const struct desktop *d) {
  int note = d->page == NOTES;
  int volumes = d->page == VOLUMES;
  const char *title = volumes ? "Files" : d->page == SYSTEM ? "System" :
                      d->page == BROWSE ? d->path : note ? "Notes" : d->files[d->index].name;
  panel(24,27,209,110,DARK);
  panel(21,24,209,110,RIM);
  panel(22,25,207,108,PANEL);
  box(23,28,205,13,RIM);
  text(31,31,SNOW,title,25);
  text(201,31,PINK,"Esc",3);
  if (volumes || d->page == BROWSE) {
    unsigned first = volumes ? 0 : d->index/UI_ROWS*UI_ROWS;
    unsigned count = volumes ? 3 : d->count;
    for (unsigned i = first; i < count && i < first+UI_ROWS; ++i) file_row(d,i);
    footer(d);
  } else if (d->page == SYSTEM) {
    text(34,50,PINK,"XilianOS 0.3-dev",16);
    text(34,63,PAPER,"Xilian-32  /  Tang Nano 20K",27);
    text(34,76,PAPER,"1920x1080  30 Hz  /  320x180",28);
    text(34,89,PAPER,"SDRAM  8 MiB",12);
    text(34,105,ICE,"RAMFS",5);
    text(84,105,JADE,d->used,3);
    text(108,105,ICE,"/ 640 KiB",9);
    box(34,119,181,4,RIM);
    box(34,119,(ram_used_kib()*181+639)/640,4,JADE);
  } else {
    for (unsigned i = 0; i < UI_LINES; ++i)
      text(34,48+i*10,PAPER,d->content[i],UI_WIDTH);
    if (note) text(34,122,JADE,"E  Edit   /   In memory",23);
    else if (d->message) text(34,122,PEACH,d->message,30);
    else text(34,122,ICE,"Up / Down  Page",15);
  }
}

// The launcher and list changes can be sent as small rectangles. All rows
// here start and end on byte boundaries. Fall back to a full draw on errors.
static void flush(int x, int y, int w, int h) {
  unsigned at = y*STRIDE+x/2;
  for (; h; --h, at += STRIDE) {
    tn20_out(SEEK_LOW,at);
    tn20_out(CONTROL,0x80 | (at>>8));
    for (int i = 0; i < w/2; ++i) tn20_out(DATA,frame[at+i]);
  }
}

int ui_wide_move(const struct desktop *d, unsigned old) {
  if (d->page == HOME) {
    dock(d);
    flush(84,146,152,29);
  } else if (d->page == VOLUMES || (d->page == BROWSE && d->count &&
                                     d->index/UI_ROWS == old/UI_ROWS)) {
    unsigned current = d->page == VOLUMES ? d->volume : d->index;
    file_row(d,old);
    file_row(d,current);
    footer(d);
    flush(28,45+12*(old%UI_ROWS),196,11);
    flush(28,45+12*(current%UI_ROWS),196,11);
    flush(28,119,196,12);
  } else return 0;
  return video_wide_showing();
}

int ui_wide(const struct desktop *d) {
  landscape();
  box(0,0,WIDTH,14,DARK);
  star(9,7,PINK);
  text(18,4,SNOW,"XilianOS",8);
  text(78,4,ICE,d->page == HOME ? "Desktop" : ui_apps[d->home],7);
  text(142,4,PINK,"Cyrene",6);
  text(213,4,PAPER,"Tab  TUI",8);
  text(274,4,JADE,"1080p",5);
  star(310,7,JADE);
  if (d->page == HOME) welcome();
  else window(d);
  dock(d);
  tn20_out(CONTROL,2);
  for (unsigned i = 0; i < sizeof frame; ++i) tn20_out(DATA,frame[i]);
  tn20_out(CONTROL,1);
  return tn20_in(CONTROL) == 0xe3;
}

void ui_wide_dump(void) { video_snapshot('W',frame,sizeof frame); }
