// SPDX-License-Identifier: GPL-3.0-only
// Native UI, real VFS and RAMFS, simulated C2 ports. No physical SD or serial I/O.
#include <assert.h>
#include <stdio.h>
#include <string.h>
#include "../kernel/ui/ui.h"
#include "../kernel/video.h"
#include "../kernel/console.h"

extern void set_board(unsigned version);
extern unsigned cursor_on, video_bytes;
extern int stalled;
static char note[UI_NOTE];

static int no_card(struct file *f, const char *path) {
  assert(f->flags == XOS_O_DIRECTORY && !strcmp(path,"/"));
  return -5;
}
const struct fs_ops fat_ops = {.open = no_card};

static void key(const char *cmd) {
  assert(ui_command(cmd, note));
  for (unsigned i = 3; i < 7; ++i) assert(!fs_active(i));
}

static void check(unsigned x, unsigned y, const char *s) {
  uint8_t ch, attr;
  for (; *s; ++s, ++x) {
    assert(video_read_cell(x,y,&ch,&attr));
    if (ch != (unsigned)*s) fprintf(stderr,"Cell %u %u got %c expected %c\n",x,y,ch,*s);
    assert(ch == (unsigned)*s);
  }
}

static void startup(unsigned version) {
  set_board(version);
  console_init();
  key("tui");
  assert(ui_active() == (version == 2));
}

static void file(const char *path, const char *contents) {
  int fd = fs_open(path, XOS_O_WRONLY | XOS_O_CREAT | XOS_O_EXCL);
  assert(fd == 3);
  assert(fs_write(fd,contents,strlen(contents)) == (int)strlen(contents));
  assert(!fs_close(fd));
}

static void pixels(uint8_t *buf) {
  assert(video_showing() && !cursor_on);
  assert(fb_read(0,buf,FB_SIZE) == FB_SIZE);
  for (unsigned i = 0; i < FB_SIZE; ++i) {
    uint8_t px;
    assert(video_pixel(i,&px) && buf[i] == px);
  }
}

// Compare each partial update with a full re-render of the same model.
// Also catch damage to the device shadow or stale fragments after a mode swap.
static void compare_move(const char *action, int partial) {
  static uint8_t incremental[FB_SIZE], full[FB_SIZE];
  unsigned before = video_bytes;
  key(action);
  if (partial) assert(video_bytes > before && video_bytes - before < FB_SIZE);
  pixels(incremental);
  key("ui toggle");
  assert(!video_showing() && !cursor_on);
  key("ui toggle");
  pixels(full);
  assert(!memcmp(incremental,full,FB_SIZE));
}

static void graphics(void) {
  ui_boot(note);
  assert(ui_active() && !video_showing());
  check(4,6,"CHOOSE A VIEW");
  key("ui next");
  key("ui open");
  assert(video_showing() && video_bytes >= FB_SIZE);
  for (unsigned i = 0; i < 4; ++i) compare_move("ui next",1);
  key("ui open");
  for (unsigned i = 0; i < 3; ++i) compare_move("ui prev",1);
  for (int i = 0; i < 9; ++i) {
    char path[] = "/ram/item0";
    path[9] += i;
    file(path, "sample");
  }
  key("ui open");
  for (unsigned i = 1; i <= 10; ++i) compare_move("ui next", i != 6 && i != 10);
  key("tui");
  check(30,6,"/ram");
  // RAMFS allocates from the high end, so the first folder is listed last.
  key("ui prev");
  check(37,15,"log");
  key("ui open");
  key("ui open");
  check(30,9,"A.[2J");
  key("gui");
  compare_move("ui next",0);
  key("ui toggle");
  check(30,9,"H");
  key("ui note Cyrene");
  key("gui");
  assert(video_showing());
  key("ui toggle");
  check(30,9,"Cyrene");
  key("ui back");
  key("ui next");
  key("gui");
  key("ui open");
  assert(video_showing());
  key("ui menu");
  assert(!video_showing());
  key("1");
  check(4,6,"WORKSPACE");
  key("ui menu");
  key("2");
  assert(video_showing());
  key("ui menu");
  key("3");
  assert(!ui_active() && !video_showing() && cursor_on);
}

int main(void) {
  startup(0);
  startup(1);
  startup(2);
  check(7,2,"XilianOS");
  assert(!cursor_on && !video_showing());
  assert(video_cell(10,9,'F',0xd0));
  assert(!ui_command("info",note));
  con_puts("Serial-only probe\r\n");
  check(7,2,"XilianOS");
  key("ui prev");
  assert(video_cell(10,18,'S',0xd0));
  key("ui next");
  key("ui open");
  key("ui open");
  check(30,22,"Empty folder");
  key("ui open");
  assert(!fs_mkdir("/ram/log"));
  file("/ram/log/msg","A\033[2J\r\nB\036\177\nC\nD\nE\nF\nG\nH\nI");
  assert(ram_used_kib() == 4);
  key("ui refresh");
  check(37,9,"log");
  key("ui open");
  check(30,6,"/ram/log");
  key("ui open");
  check(30,9,"A.[2J");
  check(30,10,"B..");
  key("ui next");
  key("ui next");
  check(30,9,"H");
  key("ui prev");
  check(30,9,"A.[2J");
  key("ui back");
  key("ui back");
  key("ui back");
  key("ui next");
  key("ui open");
  check(30,22,"Cannot open folder");
  key("ui back");
  key("ui next");
  key("ui open");
  key("ui open");
  check(30,22,"Device info only");
  key("ui back");
  key("ui back");
  key("ui next");
  key("ui open");
  check(30,19,"No note yet");
  key("ui note A quiet star");
  assert(!strcmp(note,"A quiet star"));
  check(30,9,note);
  key("ui back");
  key("ui next");
  key("ui open");
  check(47,19,"4");
  key("ui exit");
  assert(!ui_active() && cursor_on && !video_showing());
  graphics();
  screen_color(14,4);
  key("ui");
  assert(!ui_command("ls /ram",note));
  assert(!ui_active() && cursor_on);
  con_puts("xos> ");
  assert(video_cell(0,0,'x',0x4e));
  key("ui");
  stalled = 1;
  key("ui next");
  assert(!ui_active() && video_type() == VIDEO_MIRROR);
  puts("XILIANOS UI PASS");
  return 0;
}
