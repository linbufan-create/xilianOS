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
_Static_assert(sizeof canvas == HEIGHT*STRIDE, "packed wide canvas");

static void dot(int x, int y, unsigned c) {
  if ((unsigned)x >= WIDTH || (unsigned)y >= HEIGHT) return;
  uint8_t *p = canvas + y*STRIDE + x/2;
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
    memset(canvas+y*STRIDE+(x+1)/2, c*17, (w-(x&1))/2);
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

// The HD scanout expands each pixel 6x. A 6x6 glyph becomes 36x36, inside
// a 60x54 pointer target. Rows 170 and 178-179 also identify this layout
// and its active state to the USB viewer. Do not leave stale nibbles there.
enum { TASK_X = 14, TASK_Y = 171, TASK_W = 10, TASK_H = 9, TASK_STEP = 12,
       ITEM_X = 12, ITEM_Y = 55, ITEM_W = 134, ITEM_H = 16, ITEM_STEP = 17 };

static void tray_icon(int x, int y, unsigned app) {
  if (!app) {
    box(x,y,3,1,PEACH);
    box(x,y+1,6,5,PEACH);
    box(x+1,y+2,5,4,SUN);
    box(x+1,y+2,4,1,SNOW);
  } else if (app == 1) {
    box(x,y,6,6,PAPER);
    box(x,y,6,2,CORAL);
    box(x+1,y+3,4,1,HILL);
    box(x+1,y+5,3,1,HILL);
  } else if (app == 2) {
    box(x+1,y,4,6,SKY);
    box(x,y+1,6,4,SKY);
    box(x+1,y+1,4,4,JADE);
    box(x+2,y+2,2,2,RIM);
  } else {
    box(x,y,6,6,LILAC);
    box(x,y+1,6,5,DARK);
    dot(x+1,y+2,JADE);
    dot(x+2,y+3,JADE);
    dot(x+1,y+4,JADE);
    box(x+3,y+4,2,1,SNOW);
  }
}

static void task_button(const struct desktop *d, unsigned i) {
  int x = TASK_X + i*TASK_STEP;
  int selected = d->home == i;
  box(x,TASK_Y,TASK_W,TASK_H,selected ? HILL : PANEL);
  tray_icon(x+2,TASK_Y+1,i);
  if (selected && d->hidden) box(x+4,179,2,1,JADE);
  else if (selected) box(x+2,179,6,1,d->page != HOME ? JADE : PINK);
  else if (!i && d->resume != HOME) box(x+4,179,2,1,SKY);
}

static void taskbar(const struct desktop *d) {
  box(0,170,WIDTH,1,HILL);
  box(6,170,20,1,PINK);
  box(0,171,WIDTH,9,DARK);
  box(2,TASK_Y,10,TASK_H,d->page == HOME ? RIM : PANEL);
  // A small butterfly for the launcher, with a contrasting spine.
  for (int i = 0; i < 3; ++i) {
    box(4+i,172+i,1,4-i,PINK);
    box(10-i,172+i,1,4-i,PINK);
  }
  box(5,176,2,2,CORAL);
  box(8,176,2,2,CORAL);
  box(7,174,1,3,SUN);
  for (unsigned i = 0; i < 4; ++i) task_button(d,i);

  // A single-line tray. Keep the launcher independent of RAMFS contents.
  text(238,172,ICE,"RAMFS",5);
  if (d->page == HOME) {
    text(270,172,JADE,"640KiB",6);
  } else {
    char value[11];
    unsigned percent = (ram_used_kib()*100+320)/640;
    ui_number(value,percent);
    int digits = percent == 100 ? 3 : percent >= 10 ? 2 : 1;
    text(294-6*digits,172,JADE,value,3);
    text(294,172,JADE,"%",1);
  }
  box(308,TASK_Y,10,TASK_H,d->hidden ? JADE : RIM);
  box(310,172,6,5,PAPER);
  box(311,173,4,3,VIOLET);
  box(311,178,4,1,PAPER);
}

static void launcher_item(const struct desktop *d, unsigned i) {
  static const char *const shortcut[] = {"F1","F2","F3","Q"};
  int y = ITEM_Y + i*ITEM_STEP;
  int selected = d->home == i;
  box(ITEM_X,y,ITEM_W,ITEM_H,PANEL);
  if (selected) {
    panel(ITEM_X,y,ITEM_W,ITEM_H,HILL);
    box(ITEM_X,y+3,2,ITEM_H-6,PINK);
  }
  tray_icon(ITEM_X+10,y+5,i);
  text(ITEM_X+26,y+5,selected ? SNOW : PAPER,ui_apps[i],6);
  text(ITEM_X+115,y+5,selected ? PINK : ICE,shortcut[i],2);
}

static void launcher(const struct desktop *d) {
  panel(9,28,146,116,DARK);
  panel(6,25,146,116,RIM);
  panel(7,26,144,114,PANEL);
  butterfly(23,34,PINK,CORAL);
  label(40,32,SNOW,"XilianOS",8,2);
  box(13,51,132,1,HILL);
  for (unsigned i = 0; i < 4; ++i) launcher_item(d,i);
  box(13,125,132,1,HILL);
  text(16,129,ICE,"< > Select",10);
  text(82,129,JADE,"Enter Open",10);
}

// The mirror maps card and control bounds in logical pixels.
enum { CARD_X = 53, CARD_Y = 57, CARD_W = 68, CARD_H = 50, CARD_STEP = 73 };

static void task_card(const struct desktop *d, unsigned i) {
  int x = CARD_X + i*CARD_STEP;
  int focus = d->focus == i;
  panel(x,CARD_Y,CARD_W,CARD_H,focus ? PINK : HILL);
  panel(x+2,CARD_Y+2,CARD_W-4,CARD_H-4,focus ? HILL : RIM);
  char shortcut[] = {'F', (char)('1'+i), 0};
  text(x+6,63,focus ? PINK : ICE,shortcut,2);
  if (d->page != HOME && d->home == i) box(x+57,64,5,4,JADE);
  app_icon(x+27,64,i);
  text(x+(i == 2 ? 16 : 19),81,SNOW,ui_apps[i],6);
  char number[11];
  if (!i) {
    enum ui_page page = d->resume != HOME ? d->resume : d->page;
    if (page == PREVIEW) {
      unsigned scroll = d->resume == PREVIEW ? d->resume_scroll : d->scroll;
      ui_number(number,scroll/UI_LINES+1);
      text(x+13,94,ICE,"Page",4);
      text(x+43,94,ICE,number,3);
    } else text(x+13,94,ICE,page == BROWSE ? "Folder" : "Storage",7);
  } else if (i == 1) {
    text(x+10,94,ICE,*d->note ? "RAM note" : "No notes",8);
  } else {
    unsigned used = ram_used_kib();
    int digits = used >= 100 ? 3 : used >= 10 ? 2 : 1;
    ui_number(number,used);
    text(x+22-3*digits,94,ICE,number,3);
    text(x+28+3*digits,94,ICE,"KiB",3);
  }
}

static void switcher(const struct desktop *d) {
  panel(44,38,238,92,DARK);
  panel(41,35,238,92,HILL);
  panel(42,36,236,90,PANEL);
  butterfly(58,42,PINK,CORAL);
  text(74,44,SNOW,"Switch task",11);
  text(212,44,PINK,"Esc Cancel",10);
  for (unsigned i = 0; i < UI_TASKS; ++i) task_card(d,i);
  text(55,113,ICE,"F5 Next",7);
  text(111,113,ICE,"< > Move",8);
  text(193,113,JADE,"Enter Select",12);
}

// The review button is outside all result rows. A repeated row click
// therefore cannot accept a launch when the next frame arrives.
static void applications(const struct ui_launcher *p) {
  const struct ui_result *item = &p->items[p->index];
  if (p->mode == APPS_FORGET || p->mode == APPS_CONFIRM) {
    panel(35,34,256,96,DARK);
    panel(32,31,256,96,HILL);
    panel(33,32,254,94,PANEL);
    panel(48,99,84,18,RIM);
    text(60,105,PAPER,"Esc Cancel",10);
  }
  if (p->mode == APPS_FORGET) {
    butterfly(54,40,PINK,CORAL);
    text(68,43,SNOW,"Clear recent apps?",18);
    char total[] = {'0'+p->recent_count, 0};
    text(47,61,PEACH,"Recent entries to clear:",24);
    text(197,61,SNOW,total,1);
    text(47,75,PAPER,"This includes filtered-out apps.",32);
    text(47,86,ICE,"Favorites and files stay intact.",32);
    panel(201,99,77,18,PINK);
    text(207,105,DARK,"Y Clear all",11);
    return;
  }
  if (p->mode == APPS_CONFIRM) {
    app_icon(46,40,3);
    text(68,43,SNOW,"Run Linux i386 program?",23);
    text(47,61,JADE,"/ram/bin/",9);
    text(101,61,JADE,item->name,UI_APP_NAME);
    if (p->invalid_args) text(47,75,CORAL,"Invalid arguments. Edit or clear.",33);
    else if (p->args[0]) {
      text(47,75,ICE,"Args:",5);
      text(83,75,PAPER,p->args,UI_APP_ARGS);
    } else text(47,75,PAPER,"Runs once. No arguments.",24);
    text(47,86,PEACH,"Only run programs you trust.",28);
    panel(136,99,61,18,ICE);
    text(143,105,DARK,"F11 Args",8);
    panel(201,99,71,18,p->invalid_args ? RIM : JADE);
    text(216,105,p->invalid_args ? MIST : DARK,p->invalid_args ? "Blocked" : "F10 Run",7);
    return;
  }
  panel(23,22,280,120,DARK);
  panel(20,19,280,120,HILL);
  panel(21,20,278,118,PANEL);
  butterfly(40,24,PINK,CORAL);
  char count[] = {'0'+p->pin_count,'/','0'+UI_PIN_LIMIT,0};
  if (p->catalog == APPS_RECENT) {
    char recent[] = {'0'+p->recent_count,'/','0'+UI_RECENT_LIMIT,0};
    text(57,26,SNOW,"Recent",6);
    text(101,26,JADE,recent,3);
    panel(141,22,68,15,HILL);
    text(145,26,JADE,"Ctrl+R All",10);
  } else if (p->catalog == APPS_PINNED) {
    text(57,26,SNOW,"Favorites",9);
    text(117,26,SUN,count,3);
    panel(141,22,68,15,HILL);
    text(154,26,JADE,"Tab All",7);
  } else {
    text(57,26,SNOW,"Applications",12);
    if (p->pin_count) {
      text(145,26,SUN,"Pinned",6);
      text(187,26,SUN,count,3);
    }
  }
  text(233,26,PINK,"Esc Close",9);
  panel(31,40,164,16,RIM);
  text(37,44,JADE,">",1);
  text(50,44,*p->query ? SNOW : ICE,*p->query ? p->query : "F11 Search by name",UI_APP_NAME);
  panel(202,40,86,16,RIM);
  if (p->catalog == APPS_RECENT) text(209,44,ICE,"Clear filter",12);
  else text(230,44,ICE,"Clear",5);
  if (!p->count) {
    if (p->catalog == APPS_RECENT) {
      text(48,82,PEACH,p->recent_count ? "No recent matches" : "No recent apps",17);
      text(48,98,ICE,p->recent_count ? "Clear or Ctrl+R All" : "Open an app from All",20);
    } else if (p->catalog == APPS_PINNED) {
      text(48,82,PEACH,p->pin_count ? "No matching favorites" : "No favorites yet",21);
      text(48,98,ICE,p->pin_count ? "Clear or Tab All" : "Tab All, then Insert",20);
    } else {
      text(48,82,PEACH,"No matching apps",16);
      text(48,98,ICE,"Try another search",18);
    }
    return;
  }
  unsigned matched = 0;
  while (p->query[matched]) ++matched;
  unsigned first = p->index/UI_APP_ROWS*UI_APP_ROWS;
  for (unsigned i = first; i < p->count && i < first+UI_APP_ROWS; ++i) {
    const struct ui_result *r = &p->items[i];
    int y = 61+(i-first)*18;
    if (i == p->index) {
      panel(31,y,164,17,HILL);
      box(31,y+3,2,11,PINK);
    }
    tray_icon(41,y+5,r->app);
    text(57,y+5,i == p->index ? SNOW : PAPER,r->name,UI_APP_NAME);
    if (matched) box(57+6*r->match_at,y+13,6*matched-1,1,JADE);
    // The 22nd character ends at x=187. Keep the marker in the gutter.
    if (r->pinned) star(191,y+8,SUN);
  }
  int binary = item->app == UI_TASKS;
  int history = p->catalog == APPS_RECENT;
  int reorder = p->catalog == APPS_PINNED && !*p->query && p->count > 1;
  int compact = history || reorder;
  if (history) {
    panel(202,61,86,17,HILL);
    text(206,66,PINK,"Del Clear all",13);
  } else if (reorder) {
    panel(202,61,42,17,HILL);
    panel(246,61,42,17,HILL);
    text(217,66,p->index ? JADE : LILAC,"Up",2);
    text(255,66,p->index+1 < p->count ? JADE : LILAC,"Down",4);
  }
  if (compact) panel(202,80,86,52,RIM);
  else panel(202,61,86,71,RIM);
  int top = compact ? 84 : 69;
  char number[11];
  ui_number(number,p->index+1);
  text(220,top,PINK,number,2);
  text(240,top,ICE,"/",1);
  ui_number(number,p->count);
  text(257,top,PINK,number,2);
  text(215,compact ? 96 : 86,PAPER,binary ? "Linux i386" : "Desktop app",11);
  text(215,compact ? 107 : 99,ICE,binary ? "/ram/bin" : "Built in",8);
  text(209,compact ? 119 : 117,JADE,binary ? "Enter Review" : "Enter Open",12);
}

static void program_output(const struct ui_output *o) {
  panel(21,21,284,122,DARK);
  panel(18,18,284,122,HILL);
  panel(19,19,282,120,PANEL);
  app_icon(29,24,3);
  text(51,27,ICE,"Output",6);
  text(101,27,SNOW,o->name,UI_APP_NAME);
  if (o->clipped) text(254,27,PEACH,"Tail",4);
  panel(26,41,268,71,DARK);
  unsigned start = o->page*UI_OUT_ROWS;
  for (unsigned i = 0; i < UI_OUT_ROWS && start+i < o->count; ++i) {
    unsigned line = (o->first+start+i)%UI_OUT_LINES;
    text(34,46+i*9,PAPER,o->lines[line],UI_OUT_WIDTH);
  }
  if (!o->count) text(34,46,ICE,"No console output",17);
  panel(27,118,51,16,RIM);
  text(35,122,o->page ? SNOW : LILAC,"< Prev",6);
  char pages[] = {(char)('1'+o->page),' ','/',' ',(char)('0'+o->pages),0};
  text(87,122,PINK,pages,5);
  panel(125,118,51,16,RIM);
  text(133,122,o->page+1 < o->pages ? SNOW : LILAC,"Next >",6);
  panel(189,118,104,16,JADE);
  text(206,122,DARK,"Enter Return",12);
}

// Only called for a real window. Home can have the Shell favorite selected.
static int maximized(const struct desktop *d) { return d->windows[d->home].maximized; }

// A file list can be the inactive half of a split workspace. Its geometry
// and contents always belong to Files, irrespective of keyboard focus.
static enum ui_page files_page(const struct desktop *d) {
  if (!d->home) return d->page;
  return d->resume == HOME ? VOLUMES : d->resume;
}

static int tiled(const struct ui_origin *w) { return w->side && !w->maximized; }
static int tile_x(const struct ui_origin *w) { return w->side == SNAP_RIGHT ? WIDTH/2 : 0; }
static unsigned row_count(const struct desktop *d) {
  return d->windows[0].maximized || d->windows[0].side ? UI_MAX_ROWS : UI_ROWS;
}
static int row_width(const struct desktop *d) {
  const struct ui_origin *w = &d->windows[0];
  return w->maximized ? 306 : w->side ? 146 : 196;
}
static int row_x(const struct desktop *d) {
  const struct ui_origin *w = &d->windows[0];
  return w->maximized ? 7 : w->side ? tile_x(w)+7 : (int)w->x+7;
}
static int footer_y(const struct desktop *d) {
  return row_count(d) == UI_MAX_ROWS ? 134 : d->windows[0].y+98;
}

static int row_y(const struct desktop *d, unsigned i) {
  int top = row_count(d) == UI_MAX_ROWS ? 33 : d->windows[0].y+21;
  return top + 12*(i%row_count(d));
}

// Keep label widths bounded even when the current directory path is long.
static void file_row(const struct desktop *d, unsigned i) {
  static const char *const labels[] = {"RAM workspace", "SD card", "Device nodes"};
  int volumes = files_page(d) == VOLUMES;
  int selected = i == (volumes ? d->volume : d->index);
  int x = row_x(d), y = row_y(d,i);
  unsigned ink = selected ? DARK : PAPER;
  const char *name = volumes ? labels[i] : d->files[i].name;
  const char *type = volumes ? ui_volumes[i] : d->files[i].type == XOS_DT_DIR ? "DIR" :
                     d->files[i].type == XOS_DT_CHR ? "DEV" : "FILE";
  box(x,y,row_width(d),11,PANEL);
  if (selected) panel(x,y,row_width(d),11,PINK);
  text(x+5,y+2,selected ? HILL : JADE,type,4);
  const struct ui_origin *w = &d->windows[0];
  text(x+39,y+2,ink,name,w->maximized ? 32 : w->side ? 17 : 25);
  if (w->maximized) {
    if (volumes) {
      static const char *const kind[] = {"640 KiB", "FAT32", "Virtual"};
      text(260,y+2,ink,kind[i],7);
    } else if (d->files[i].type == XOS_DT_REG) {
      char size[11];
      ui_number(size,d->sizes[i]);
      unsigned n = 0;
      while (size[n]) ++n;
      text(296-6*n,y+2,ink,size,n);
      text(302,y+2,ink,"B",1);
    }
  }
}

static void footer(const struct desktop *d) {
  char n[11];
  int x = row_x(d)-7, y = footer_y(d);
  int right = x+row_width(d);
  box(x+7,y-3,row_width(d),12,PANEL);
  const char *message = !d->home ? d->message : d->resume == HOME ? 0 : d->resume_message;
  if (message) text(x+11,y,PEACH,message,23);
  else if (files_page(d) == BROWSE && d->count) {
    ui_number(n,d->sizes[d->index]);
    text(x+11,y,ICE,n,10);
    text(x+74,y,LILAC,"bytes",5);
    if (d->windows[0].maximized) text(122,y,JADE,"R Refresh",9);
    ui_number(n,d->index+1);
    text(right-36,y,PINK,n,2);
    text(right-22,y,LILAC,"/",1);
    ui_number(n,d->count);
    text(right-12,y,PINK,n,2);
  } else text(x+11,y,ICE,"Enter  Browse read-only",23);
}

static void listing(const struct desktop *d) {
  unsigned rows = row_count(d);
  int volumes = files_page(d) == VOLUMES;
  unsigned first = volumes ? 0 : d->index/rows*rows;
  unsigned count = volumes ? 3 : d->count;
  for (unsigned i = first; i < count && i < first+rows; ++i) file_row(d,i);
  footer(d);
}

static void tile(const struct desktop *d, unsigned app) {
  const struct ui_origin *w = &d->windows[app];
  int x = tile_x(w), focus = app == d->home;
  enum ui_page page = app == 1 ? NOTES : app == 2 ? SYSTEM : files_page(d);
  const char *title = page == BROWSE ? d->path :
                      page == PREVIEW ? d->files[d->index].name : ui_apps[app];
  box(x,14,160,132,PANEL);
  box(x,14,160,16,focus ? HILL : RIM);
  box(x+(x ? 0 : 159),14,1,132,DARK);
  app_icon(x+5,15,app);
  text(x+23,19,focus ? SNOW : PAPER,title,13);
  if (focus) {
    text(x+110,19,JADE,x ? "F8" : "F7",2);
    text(x+135,19,PINK,"Esc",3);
  } else {
    char shortcut[] = {'F',(char)('1'+app),0};
    text(x+105,19,JADE,shortcut,2);
    text(x+123,19,ICE,"Focus",5);
  }
  if (page == BROWSE || page == VOLUMES) listing(d);
  else if (page == PREVIEW) {
    for (unsigned i = 0; i < UI_LINES; ++i)
      text(x+11,41+12*i,PAPER,d->documents[0][i],UI_WIDTH);
    const char *message = focus ? d->message : d->resume_message;
    if (message) text(x+11,134,PEACH,message,23);
    else {
      char number[11];
      ui_number(number,(focus ? d->scroll : d->resume_scroll)/UI_LINES+1);
      text(x+11,134,ICE,"Page",4);
      text(x+41,134,JADE,number,3);
    }
  } else if (page == NOTES) {
    panel(x+6,35,148,91,RIM);
    for (unsigned i = 0; i < 5; ++i) {
      text(x+11,42+16*i,PAPER,d->documents[1][i],UI_WIDTH);
      box(x+11,52+16*i,138,1,HILL);
    }
    if (!*d->note) text(x+11,42,PEACH,"No note yet",11);
    text(x+11,134,JADE,focus ? "E Edit note" : "In memory only",14);
  } else {
    text(x+11,43,PINK,"XilianOS 0.3-dev",16);
    text(x+11,58,PAPER,"Xilian-32 / Nano 20K",20);
    text(x+11,73,PAPER,"1920x1080 / 30 Hz",17);
    text(x+11,88,ICE,"8 MiB SDRAM",11);
    char number[11];
    unsigned used = ram_used_kib();
    ui_number(number,used);
    text(x+11,110,PAPER,"RAMFS",5);
    text(x+51,110,JADE,number,3);
    text(x+75,110,ICE,"/ 640 KiB",9);
    box(x+11,124,138,6,HILL);
    box(x+11,124,(used*138+639)/640,6,JADE);
  }
}

static void expanded_document(const struct desktop *d) {
  if (d->page == NOTES) {
    panel(7,35,306,92,RIM);
    box(14,42,2,78,PINK);
    for (unsigned i = 0; i < 3; ++i) {
      label(22,46+24*i,PAPER,d->content[i],UI_WIDTH,2);
      box(22,63+24*i,277,1,HILL);
    }
    if (d->message) text(22,46,PEACH,d->message,30);
    text(12,134,JADE,"E Edit note",11);
    text(224,134,ICE,"In memory only",14);
    return;
  }
  unsigned page = d->scroll/UI_LINES;
  unsigned pages = (d->lines+UI_LINES-1)/UI_LINES;
  char n[11];
  for (unsigned i = 0; i < 2; ++i) {
    int x = 7+156*i;
    unsigned at = (page & ~1u)+i;
    if (i && at >= pages) {
      panel(x,34,150,94,RIM);
      text(x+8,42,PINK,"File details",12);
      text(x+8,61,PAPER,d->files[d->index].name,22);
      ui_number(n,d->sizes[d->index]);
      text(x+8,78,JADE,n,10);
      text(x+72,78,ICE,"bytes",5);
      text(x+8,106,ICE,"Read-only preview",17);
      continue;
    }
    int current = at == page;
    panel(x,34,150,94,current ? HILL : RIM);
    box(x+6,34,138,2,current ? PINK : LILAC);
    text(x+6,40,current ? PINK : ICE,"Page",4);
    ui_number(n,at+1);
    text(x+36,40,PAPER,n,3);
    for (unsigned j = 0; j < UI_LINES; ++j)
      text(x+6,53+10*j,current ? SNOW : PAPER,
           current ? d->content[j] : d->adjacent[j],UI_WIDTH);
  }
  text(12,134,d->message ? PEACH : ICE,d->message ? d->message : "Up / Down  Page",30);
}

static void expanded_system(const struct desktop *d) {
  panel(7,35,150,55,RIM);
  panel(163,35,150,55,RIM);
  app_icon(16,42,2);
  text(36,45,PINK,"XilianOS 0.3-dev",16);
  text(16,61,PAPER,"Xilian-32 / Nano 20K",20);
  text(16,74,ICE,"8 MiB SDRAM",11);
  text(172,45,PINK,"Display",7);
  text(172,61,PAPER,"1920x1080 / 30 Hz",17);
  text(172,74,ICE,"320x180 / 16 colors",19);
  panel(7,95,306,33,RIM);
  text(16,101,PAPER,"RAMFS",5);
  text(60,101,JADE,d->used,3);
  text(84,101,ICE,"/ 640 KiB",9);
  int present = ram_executable(XOS_PACMAN_PATH);
  text(221,101,present ? JADE : ICE,present ? "pacman  RAM" : "pacman  --",11);
  box(16,115,288,6,HILL);
  box(16,115,(ram_used_kib()*288+639)/640,6,JADE);
  text(12,134,ICE,"XilianOS / Cyrene",17);
}

static void window(const struct desktop *d) {
  if (tiled(&d->windows[d->home])) {
    tile(d,d->home);
    unsigned other = ui_companion(d);
    if (other < UI_TASKS) tile(d,other);
    return;
  }
  int x = d->windows[d->home].x, y = d->windows[d->home].y;
  int note = d->page == NOTES;
  int volumes = d->page == VOLUMES;
  const char *title = volumes ? "Files" : d->page == SYSTEM ? "System" :
                      d->page == BROWSE ? d->path : note ? "Notes" : d->files[d->index].name;
  if (maximized(d)) {
    box(0,14,WIDTH,132,PANEL);
    box(0,14,WIDTH,16,RIM);
    text(10,19,SNOW,title,34);
    text(225,19,JADE,"F6 Restore",10);
    text(293,19,PINK,"Esc",3);
  } else {
    panel(x+3,y+3,209,110,DARK);
    panel(x,y,209,110,RIM);
    panel(x+1,y+1,207,108,PANEL);
    box(x+2,y+4,205,13,RIM);
    text(x+10,y+7,SNOW,title,25);
    text(x+180,y+7,PINK,"Esc",3);
  }
  if (volumes || d->page == BROWSE) {
    listing(d);
  } else if (maximized(d)) {
    if (d->page == SYSTEM) expanded_system(d);
    else expanded_document(d);
  } else if (d->page == SYSTEM) {
    text(x+13,y+26,PINK,"XilianOS 0.3-dev",16);
    text(x+13,y+39,PAPER,"Xilian-32  /  Tang Nano 20K",27);
    text(x+13,y+52,PAPER,"1920x1080  30 Hz  /  320x180",28);
    text(x+13,y+65,PAPER,"SDRAM  8 MiB",12);
    int present = ram_executable(XOS_PACMAN_PATH);
    text(x+110,y+65,present ? JADE : ICE,present ? "pacman  RAM" : "pacman  --",11);
    text(x+13,y+81,ICE,"RAMFS",5);
    text(x+63,y+81,JADE,d->used,3);
    text(x+87,y+81,ICE,"/ 640 KiB",9);
    box(x+13,y+95,181,4,RIM);
    box(x+13,y+95,(ram_used_kib()*181+639)/640,4,JADE);
  } else {
    for (unsigned i = 0; i < UI_LINES; ++i)
      text(x+13,y+24+i*10,PAPER,d->content[i],UI_WIDTH);
    if (note) text(x+13,y+98,JADE,"E  Edit   /   In memory",23);
    else if (d->message) text(x+13,y+98,PEACH,d->message,30);
    else text(x+13,y+98,ICE,"Up / Down  Page",15);
  }
}

// Include both edge bytes of odd-aligned rows. The neighboring nibbles
// still contain the pixels from the last full draw.
static void flush(int x, int y, int w, int h) {
  unsigned at = y*STRIDE+x/2;
  int bytes = (w + (x&1) + 1)/2;
  for (; h; --h, at += STRIDE) {
    tn20_out(SEEK_LOW,at);
    tn20_out(CONTROL,0x80 | (at>>8));
    for (int i = 0; i < bytes; ++i) tn20_out(DATA,canvas[at+i]);
  }
}

int ui_wide_move(const struct desktop *d, unsigned old) {
  if (d->switching) {
    for (unsigned pass = 0; pass < 2; ++pass) {
      unsigned i = pass ? d->focus : old;
      task_card(d,i);
      flush(CARD_X+i*CARD_STEP,CARD_Y,CARD_W,CARD_H);
    }
  } else if (d->page == HOME) {
    // Repaint only the two changing slots in both the menu and panel.
    for (unsigned pass = 0; pass < 2; ++pass) {
      unsigned i = pass ? d->home : old;
      launcher_item(d,i);
      task_button(d,i);
      flush(ITEM_X,ITEM_Y+i*ITEM_STEP,ITEM_W,ITEM_H);
      flush(TASK_X+i*TASK_STEP,TASK_Y,TASK_W,TASK_H);
    }
  } else if (d->page == VOLUMES || (d->page == BROWSE && d->count &&
                                     d->index/row_count(d) == old/row_count(d))) {
    unsigned current = d->page == VOLUMES ? d->volume : d->index;
    file_row(d,old);
    file_row(d,current);
    footer(d);
    int x = row_x(d), width = row_width(d);
    flush(x,row_y(d,old),width,11);
    flush(x,row_y(d,current),width,11);
    flush(x,footer_y(d)-3,width,12);
  } else return 0;
  return video_wide_showing();
}

int ui_wide(const struct desktop *d) {
  // The last 24 landscape rows now remain visible under the window.
  landscape();
  box(0,0,WIDTH,14,DARK);
  star(9,7,PINK);
  text(18,4,SNOW,"XilianOS",8);
  text(78,4,ICE,d->apps.mode == APPS_OUTPUT ? "F12" : d->apps.mode ? "F9 Apps" : d->switching ? "Tasks" :
       d->page == HOME || d->hidden ? "Desktop" : ui_apps[d->home],7);
  if (d->hidden && !d->switching && !d->apps.mode) text(142,4,JADE,"F4 Restore",10);
  else text(142,4,PINK,"Cyrene",6);
  text(213,4,PAPER,d->apps.mode ? "Esc Back" : "Tab  TUI",8);
  text(274,4,JADE,"1080p",5);
  star(310,7,JADE);
  if (d->apps.mode == APPS_OUTPUT) program_output(&d->output);
  else if (d->apps.mode) applications(&d->apps);
  else if (d->switching) switcher(d);
  else if (d->page == HOME) launcher(d);
  else if (!d->hidden) window(d);
  taskbar(d);
  tn20_out(CONTROL,2);
  for (unsigned i = 0; i < sizeof canvas; ++i) tn20_out(DATA,canvas[i]);
  tn20_out(CONTROL,1);
  return tn20_in(CONTROL) == 0xe3;
}

void ui_wide_dump(void) { video_snapshot('W',canvas,sizeof canvas); }
