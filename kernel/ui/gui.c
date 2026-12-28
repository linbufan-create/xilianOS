// SPDX-License-Identifier: GPL-3.0-only
// Keyboard-operated 160x120 desktop using the C2 framebuffer driver.
#include "ui.h"
#include "pixels.h"

static void pill(int x, int y, int w, int h, unsigned color) {
  px_box(x+2,y,w-4,1,color);
  px_box(x+1,y+1,w-2,1,color);
  px_box(x,y+2,w,h-4,color);
  px_box(x+1,y+h-2,w-2,1,color);
  px_box(x+2,y+h-1,w-4,1,color);
}

static void window(int x, int y, int w, int h) {
  px_box(x+3,y+h,w-4,2,PLUM);
  px_box(x+w,y+4,1,h-4,PLUM);
  px_box(x+2,y,w-4,1,BLUSH);
  px_box(x+2,y+h-1,w-4,1,BLUSH);
  px_box(x,y+2,1,h-4,BLUSH);
  px_box(x+w-1,y+2,1,h-4,BLUSH);
  px_dot(x+1,y+1,BLUSH);
  px_dot(x+w-2,y+1,BLUSH);
  px_dot(x+1,y+h-2,BLUSH);
  px_dot(x+w-2,y+h-2,BLUSH);
  px_box(x+2,y+1,w-4,1,NIGHT);
  px_box(x+1,y+2,w-2,h-4,NIGHT);
  px_box(x+2,y+h-2,w-4,1,NIGHT);
}

static void top(void) {
  px_box(0,0,160,13,NIGHT);
  px_icon(4,3,ROSE,4);
  px_text(15,3,WHITE,"XilianOS",8);
  // Two fixed pixel glyphs for the Cyrene wordmark (U+6614, U+6D9F).
  static const char mark[][27] = {
    "...#...#...  .#......#....",
    ".#########.  ..#.#.#######",
    "...#...#...  .....#.#..#..",
    "...#...#...  #.....#...#..",
    "###########  .#..##.######",
    "...........  .....#....#..",
    "..#######..  .....#.######",
    "..#.....#..  ..#..#....#..",
    "..#######..  .#...#....#..",
    "..#.....#..  #...#.#......",
    "..#######..  ...#...######"
  };
  for (unsigned y = 0; y < 11; ++y)
    for (unsigned x = 0; x < 26; ++x)
      if (mark[y][x] == '#') px_dot(65+x,1+y,BLUSH);
  px_text(94,3,BLUSH,"Cyrene",6);
  pill(133,1,25,11,BLUSH);
  px_text(137,3,INK,"GUI",3);
}

static void dock_row(const struct desktop *d, unsigned i) {
  int y = 42+14*i;
  int selected = d->home == i;
  pill(9,y-2,61,12,selected ? BLUSH : NIGHT);
  px_icon(12,y,selected ? NIGHT : ROSE,i);
  px_text(25,y,selected ? NIGHT : WHITE,ui_apps[i],6);
  if (selected) px_text(62,y,NIGHT,">",1);
}

static void dock(const struct desktop *d) {
  window(5,21,69,78);
  px_text(12,28,AQUA,"Workspace",9);
  for (unsigned i = 0; i < 4; ++i) dock_row(d,i);
}

static void file_row(const struct desktop *d, unsigned i) {
  static const char *const labels[] = {"RAM workspace", "SD card", "Device nodes"};
  int volumes = d->page == VOLUMES;
  int y = 34 + 10*(i%UI_ROWS);
  int on = i == (volumes ? d->volume : d->index);
  unsigned icon = volumes || d->files[i].type == XOS_DT_DIR ? 0 :
                  d->files[i].type == XOS_DT_CHR ? 2 : 1;
  pill(9,y-1,142,9,on ? BLUSH : NIGHT);
  px_icon(11,y,on ? INK : AQUA,icon);
  px_text(23,y,on ? INK : WHITE,volumes ? labels[i] : d->files[i].name,21);
  if (volumes) px_text(118,y,on ? NIGHT : HAZE,ui_volumes[i],4);
}

static void footer(const struct desktop *d) {
  if (d->message) px_text(11,95,GOLD,d->message,23);
  else if (d->page == BROWSE && d->count) {
    char n[11];
    ui_number(n,d->sizes[d->index]);
    px_text(11,95,HAZE,"Bytes",5);
    px_text(47,95,AQUA,n,10);
    ui_number(n,d->index+1);
    px_text(117,95,PETAL,n,2);
    px_text(130,95,HAZE,"/",1);
    ui_number(n,d->count);
    px_text(137,95,PETAL,n,2);
  } else px_text(11,95,HAZE,"Read-only browser",17);
}

static void files(const struct desktop *d) {
  int volumes = d->page == VOLUMES;
  unsigned count = volumes ? 3 : d->count;
  unsigned first = volumes ? 0 : d->index / UI_ROWS * UI_ROWS;
  px_text(11,22,BLUSH,volumes ? "Storage" : d->path,23);
  for (unsigned i = first; i < count && i < first+UI_ROWS; ++i) file_row(d,i);
  footer(d);
}

// Partial updates use the same drawing code as a full render. Any error
// or page boundary falls back to recomposing the entire frame.
static int update(int x, int y, int w, int h) {
  for (int i = 0; i < h; ++i) {
    unsigned pos = (y+i)*FB_WIDTH+x;
    if (fb_write(pos,canvas+pos,w) != w) return 0;
  }
  return 1;
}

static int item(const struct desktop *d, unsigned i) {
  if (d->page == HOME) {
    dock_row(d,i);
    return update(9,40+i*14,61,12);
  }
  file_row(d,i);
  return update(9,33+(i%UI_ROWS)*10,142,9);
}

int ui_gui_move(const struct desktop *d, unsigned old) {
  if (video_wide_showing()) return ui_wide_move(d, old);
  if (!video_showing()) return 0;
  if (d->page == HOME || d->page == VOLUMES)
    return item(d,old) && item(d,d->page == HOME ? d->home : d->volume);
  if (d->page == BROWSE && d->count && d->index/UI_ROWS == old/UI_ROWS) {
    px_box(11,95,138,7,NIGHT);
    footer(d);
    return item(d,old) && item(d,d->index) && update(11,95,138,7);
  }
  return 0;
}

static void system_page(const struct desktop *d) {
  px_text(11,22,BLUSH,"System",6);
  px_text(11,35,WHITE,"XilianOS 0.3-dev",16);
  px_text(11,45,AQUA,"Xilian-32 / Nano 20K",20);
  px_text(11,55,WHITE,"SDRAM  8 MiB",12);
  int present = ram_executable(XOS_PACMAN_PATH);
  px_text(93,55,present ? MINT : HAZE,present ? "pacman +" : "pacman -",8);
  px_text(11,65,WHITE,"Video  C2 160x120",17);
  px_text(11,78,HAZE,"RAMFS",5);
  px_text(53,78,WHITE,d->used,3);
  px_text(75,78,HAZE,"/ 640 KiB",9);
  px_box(11,91,138,5,PLUM);
  unsigned used = ram_used_kib();
  if (used) px_box(11,91,(used*138+639)/640,5,MINT);
}

static void document(const struct desktop *d) {
  int note = d->page == NOTES;
  px_text(11,22,BLUSH,note ? "Notes  /  RAM" : d->files[d->index].name,23);
  for (unsigned i = 0; i < UI_LINES; ++i)
    px_text(11,33+i*8,WHITE,d->content[i],UI_WIDTH);
  if (note && d->message) px_text(11,95,GOLD,"No note yet  /  E Edit",22);
  else if (d->message) px_text(11,95,GOLD,d->message,18);
  else if (note) px_text(11,95,AQUA,"E  Edit note",12);
  else px_text(11,95,HAZE,"Up/Down  Page",13);
  if (!note) {
    char n[11];
    ui_number(n,d->scroll/UI_LINES+1);
    px_text(129,95,AQUA,n,3);
  }
}

int ui_gui(const struct desktop *d) {
  video_cursor(0);
  if (video_wide()) return ui_wide(d);
  px_sky();
  top();
  if (d->page == HOME) dock(d);
  else {
    window(5,17,150,89);
    px_box(10,31,140,1,PLUM);
    if (d->page == SYSTEM) system_page(d);
    else if (d->page == VOLUMES || d->page == BROWSE) files(d);
    else document(d);
  }
  px_box(0,109,160,11,NIGHT);
  px_text(4,111,AQUA,d->resume != HOME ? "F1 Files" :
          d->page == HOME ? "Enter Open" : "Esc Back",10);
  px_text(73,111,WHITE,"Tab TUI",7);
  px_text(126,111,BLUSH,"Q CLI",5);
  return fb_write(0,canvas,FB_SIZE) == FB_SIZE;
}
