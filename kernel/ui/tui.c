// SPDX-License-Identifier: GPL-3.0-only
// Native 80x30 C2 text surface. Never send panel text to the serial port.
#include "ui.h"
#include "../video.h"

enum { NIGHT = 0, SEA = 4, VIOLET = 5, ICE = 7, MUTED, ROSE, MINT, GOLD, SKY, PINK, AQUA, WHITE };

static void text(unsigned x, unsigned y, unsigned fg, unsigned bg, const char *s, unsigned n) {
  if (x >= COLS || y >= ROWS) return;
  video_move(x,y);
  video_ink(fg | (bg << 4));
  while (*s && n && x++ < COLS) {
    unsigned ch = (unsigned char)*s++;
    video_char(ch >= 32 && ch < 127 ? (char)ch : '?');
    --n;
  }
}

static void label(unsigned x, unsigned y, unsigned color, const char *s) {
  text(x,y,color,NIGHT,s,COLS-x);
}

static void band(unsigned x, unsigned y, unsigned n, unsigned color) {
  static const char blank[] =
    "                                                                                ";
  text(x,y,color,color,blank,n);
}

static void count(unsigned x, unsigned y, unsigned n) {
  char buf[11];
  ui_number(buf,n);
  label(x,y,AQUA,buf);
}

static void sky(void) {
  static const char *const petals[] = {
    "                  /\\",
    "          .      /  \\      .",
    "          |\\    / /\\ \\    /|",
    "          | \\  / /  \\ \\  / |",
    "    .____  \\ \\/ /    \\ \\/ /  ____.",
    "     \\   '-.\\  /  /\\  \\  /.-'   /",
    "      '._    \\/  /  \\  \\/    _.'",
    "         '--._\\  \\  /  /_.--'",
    "               '._\\/_.'",
    "       - -  --==  *   ==--  - -",
    "            ~~-  ...  -~~",
    "                 ~~~"
  };
  for (unsigned i = 0; i < 12; ++i)
    label(33,7+i,i < 4 ? PINK : i < 7 ? WHITE : i < 9 ? ROSE : SKY,petals[i]);
  label(32,8,SKY,"+");
  label(37,6,ICE,".");
  label(65,7,AQUA,"*");
  label(72,12,PINK,".");
  label(33,15,PINK,"*");
  label(64,17,ICE,".");
  label(71,18,SKY,"+");
}

static void files(const struct desktop *d) {
  int volumes = d->page == VOLUMES;
  unsigned selected = volumes ? d->volume : d->index;
  unsigned items = volumes ? 3 : d->count;
  unsigned first = selected / UI_ROWS * UI_ROWS;
  static const char *const descriptions[] = {"RAM workspace", "SD card", "Devices"};
  text(30,6,PINK,NIGHT,volumes ? "Storage" : d->path,45);
  if (!volumes && d->count) {
    count(66,5,selected+1);
    label(69,5,MUTED,"/");
    count(71,5,items);
  }
  for (unsigned i = first; i < items && i < first+UI_ROWS; ++i) {
    unsigned row = 9+(i-first)*2, on = i == selected;
    unsigned bg = on ? SEA : NIGHT;
    if (on) band(29,row,46,bg);
    const char *tag = volumes ? ui_volumes[i] : d->files[i].type == XOS_DT_DIR ?
      "DIR" : d->files[i].type == XOS_DT_CHR ? "DEV" : "FILE";
    text(30,row,on ? WHITE : AQUA,bg,tag,5);
    text(37,row,on ? WHITE : ICE,bg,volumes ? descriptions[i] : d->files[i].name,37);
  }
  if (d->message) label(30,22,GOLD,d->message);
  else if (!volumes && items) {
    char buf[11];
    ui_number(buf,d->sizes[selected]);
    label(30,22,MUTED,"Bytes");
    label(37,22,AQUA,buf);
    label(57,22,MUTED,"R  Refresh");
  } else label(30,22,MUTED,"Read-only browser");
}

static void panel(const struct desktop *d) {
  if (d->page == CHOOSE) {
    sky();
    label(40,20,PINK,"C Y R E N E");
    label(30,22,ICE,"Type 1, 2 or 3 in the serial shell");
  } else if (d->page == HOME) {
    static const char *const hints[] = {
      "Browse RAM, SD or device files", "Keep one note until reset",
      "View hardware and RAM usage", "Return to the serial shell"
    };
    sky();
    label(40,20,PINK,"C Y R E N E");
    label(30,22,ICE,hints[d->home]);
  } else if (d->page == VOLUMES || d->page == BROWSE) files(d);
  else if (d->page == SYSTEM) {
    label(30,6,PINK,"System");
    const char *keys[] = {"Kernel", "Processor", "Board", "SDRAM", "Video", "RAMFS used"};
    const char *values[] = {"XilianOS 0.3-dev", "Xilian-32", "Tang Nano 20K",
                            "8 MiB", "C2   /   RGB332", d->used};
    for (unsigned i = 0; i < 6; ++i) {
      label(30,9+2*i,SKY,keys[i]);
      label(47,9+2*i,WHITE,values[i]);
    }
    label(52,19,ICE,"/ 640 KiB");
    label(30,21,SKY,"pacman");
    label(47,21,WHITE,ram_executable(XOS_PACMAN_PATH) ? "/ram/bin/pacman" : "Not staged");
    label(30,23,MUTED,"Input   USB serial  /  562500 baud");
  } else {
    int memo = d->page == NOTES;
    text(30,6,PINK,NIGHT,memo ? "Notes   /   RAM" : d->files[d->index].name,44);
    for (unsigned i = 0; i < UI_LINES; ++i) label(30,9+i,ICE,d->content[i]);
    if (d->message) label(30,19,GOLD,d->message);
    if (memo) label(30,22,AQUA,"E  Edit note   /   ui note TEXT");
    else {
      label(30,22,MUTED,"Page");
      count(36,22,d->scroll/UI_LINES+1);
      label(43,22,MUTED,"Up / Down   Page");
    }
  }
}

void ui_tui(const struct desktop *d) {
  static const char *const modes[] = {"Text   / TUI", "Pixel  / GUI", "Shell"};
  int menu = d->page == CHOOSE;
  video_ink(ICE);
  video_clear();
  if (video_type() != VIDEO_DIRECT) return;
  video_cursor(0);
  label(4,2,PINK,"*");
  label(7,2,WHITE,"XilianOS");
  label(18,2,MUTED,"/");
  label(21,2,AQUA,"Cyrene");
  label(58,2,SKY,"Tang Nano 20K");
  text(72,2,NIGHT,PINK,menu ? " MENU " : " TUI ",6);
  label(4,4,MUTED,"-----------------------------------------------------------------------");
  label(4,6,SKY,menu ? "CHOOSE A VIEW" : "WORKSPACE");
  for (unsigned i = 0; i < (menu ? 3u : 4u); ++i) {
    unsigned y = 9 + 3*i;
    unsigned on = (menu ? d->choice : d->home) == i;
    unsigned bg = on ? PINK : NIGHT;
    if (on) band(4,y,19,bg);
    char id[] = {'0',(char)('1'+i),0};
    text(5,y,on ? NIGHT : MUTED,bg,id,2);
    text(10,y,on ? NIGHT : ICE,bg,menu ? modes[i] : ui_apps[i],12);
  }
  if (d->resume != HOME) label(18,9,SKY,"F1");
  for (unsigned y = 6; y < 24; ++y) label(25,y,MUTED,"|");
  label(4,22,MINT,"+");
  label(6,22,ICE,"USB serial");
  panel(d);
  label(4,25,MUTED,"-----------------------------------------------------------------------");
  label(4,27,AQUA,"Up/Down");
  label(12,27,ICE,"Move");
  label(21,27,AQUA,"Enter");
  label(27,27,ICE,"Open");
  label(36,27,AQUA,"Esc");
  label(40,27,ICE,"Back");
  label(50,27,PINK,"Tab");
  label(54,27,ICE,"GUI");
  label(66,27,PINK,"Q");
  label(68,27,ICE,"Shell");
  video_graphics(0);
}
