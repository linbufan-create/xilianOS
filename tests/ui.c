// SPDX-License-Identifier: GPL-3.0-only
// Native UI, real VFS and RAMFS, simulated C2 ports. No physical SD or serial I/O.
#include <assert.h>
#include <stdio.h>
#include <string.h>
#include "../kernel/app.h"
#include "../kernel/ui/pixels.h"
#include "../kernel/ui/ui.h"
#include "../kernel/video.h"
#include "../kernel/console.h"

extern void set_board(unsigned version);
extern unsigned cursor_on, video_bytes;
extern unsigned serial_bytes;
extern uint8_t wide_frame[28800];
extern int stalled;
static char note[UI_NOTE];
static unsigned sd_opens;
static unsigned launches;
static unsigned resize_to;
static const char *recent_program;

// Only the dispatch boundary is mocked here. The i386 desktop regression
// runs an actual Linux ELF from the guest's volatile executable directory.
int run_app(char *args, int linux_abi, const char *executable) {
  assert(!ui_active() && linux_abi == 1 && !executable);
  if (recent_program) {
    assert(!strcmp(args,recent_program));
    recent_program = NULL;
    return 1;
  }
  assert(!strcmp(args,"/ram/bin/test-app"));
  ++launches;
  if (resize_to) {
    char data[1025];
    assert(resize_to <= sizeof data);
    memset(data,resize_to == 3 ? 'z' : 'A',resize_to);
    int fd = fs_open("/ram/a",XOS_O_WRONLY | XOS_O_TRUNC);
    assert(fd >= 3 && fs_write(fd,data,resize_to) == (int)resize_to);
    assert(!fs_close(fd));
  } else if (launches == 1) con_puts("Loader rejected image\r\n");
  else if (launches == 2) {
    for (unsigned i = 0; i < 42; ++i) con_putc('A');
    con_puts("\r\n\r\nB\tC\033[2J\n");
    for (unsigned i = 0; i < 43; ++i) con_putc('D');
    con_puts("\nEnd\nExit 2\r\n");
  } else if (launches == 3) {
    for (unsigned i = 0; i < 45; ++i) {
      char line[16];
      snprintf(line,sizeof line,"row %02u\r\n",i);
      con_puts(line);
    }
  }
  return launches != 1;
}

static int no_card(struct file *f, const char *path) {
  assert(f->flags == XOS_O_DIRECTORY && !strcmp(path,"/"));
  ++sd_opens;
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

static void ignored(const char *action) {
  unsigned before = video_bytes;
  key(action);
  assert(video_bytes == before);
}

static void ignore_app_jumps(void) {
  ignored("ui first");
  ignored("ui last");
  ignored("ui pageup");
  ignored("ui pagedown");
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
  ignored("ui desktop");
  ignored("ui switch");
  ignored("ui maximize");
  ignored("ui snap right");
  ignored("ui apps");
  ignored("ui pin");
  ignored("ui favorites");
  ignored("ui recent");
  ignore_app_jumps();
  ignored("ui move 0 14");
  ignored("ui row 3");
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
  check(18,9,"F1");
  key("gui");
  key("ui system");
  key("ui files");
  key("tui");
  check(30,6,"msg");
  check(30,9,"H");
  check(18,9,"  ");
  key("ui notes");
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

// Capture bytes received by the simulated port, independent of the renderer.
static void wide_save(const char *dir, const char *name) {
  assert(ui_active() && video_wide_showing() && !cursor_on);
  if (!dir) return;
  char path[4096];
  int len = snprintf(path,sizeof path,"%s/%s.bin",dir,name);
  assert(len > 0 && (size_t)len < sizeof path);
  FILE *out = fopen(path,"wb");
  assert(out);
  assert(fwrite(wide_frame,1,sizeof wide_frame,out) == sizeof wide_frame);
  assert(!fclose(out));
}

static void wide_move(const char *action, int partial) {
  static uint8_t saved[sizeof wide_frame];
  memcpy(saved,wide_frame,sizeof saved);
  unsigned before = video_bytes;
  key(action);
  assert(video_wide_showing() && !cursor_on && video_bytes > before);
  if (partial) assert(video_bytes - before < sizeof saved);
  assert(memcmp(saved,wide_frame,sizeof saved));
  memcpy(saved,wide_frame,sizeof saved);
  key("ui toggle");
  assert(!video_showing() && !cursor_on);
  before = video_bytes;
  key("ui toggle");
  assert(video_wide_showing() && !cursor_on);
  assert(video_bytes - before == sizeof saved);
  assert(!memcmp(saved,wide_frame,sizeof saved));
}

static unsigned color_at(const uint8_t *frame, unsigned x, unsigned y) {
  unsigned pair = frame[160*y+x/2];
  return x&1 ? pair&15 : pair>>4;
}

// The USB viewer uses the entire two-tone edge to distinguish the fixed
// taskbar from older HD kernels. Pink marks focus, mint the foreground app.
static void check_panel(unsigned selected, int home) {
  for (unsigned x = 0; x < 320; ++x)
    assert(color_at(wide_frame,x,170) == (x >= 6 && x < 26 ? 7 : 3));
  for (unsigned i = 0; i < 4; ++i) {
    unsigned ink = selected == i ? (home ? 7 : 11) : 1;
    for (unsigned x = 16+12*i; x < 22+12*i; ++x) {
      assert(color_at(wide_frame,x,178) == (selected == i ? 3 : 1));
      if (i || selected == i || x < 18 || x >= 20)
        assert(color_at(wide_frame,x,179) == ink);
      else assert(color_at(wide_frame,x,179) == ink || color_at(wide_frame,x,179) == 12);
    }
    if (home) assert(color_at(wide_frame,12,58+17*i) == (selected == i ? 7 : 1));
  }
}

// Compare every pixel inside the window (apart from its rounded corners)
// to the unshifted view. The top bar and taskbar must stay put.
static void drag(const char *action, unsigned x, unsigned y) {
  static uint8_t start[sizeof wide_frame];
  memcpy(start,wide_frame,sizeof start);
  wide_move(action,0);
  assert(!memcmp(start,wide_frame,14*160));
  assert(!memcmp(start+146*160,wide_frame+146*160,34*160));
  for (unsigned j = 0; j < 110; ++j) {
    for (unsigned i = 3; i < 206; ++i) {
      assert(color_at(start,21+i,24+j) == color_at(wide_frame,x+i,y+j));
    }
  }
}

static void wide_windows(void) {
  static uint8_t files[sizeof wide_frame], notes[sizeof wide_frame], system[sizeof wide_frame];
  key("ui home");
  ignored("ui maximize");
  ignored("ui desktop");
  ignored("ui move 0 14");
  ignored("ui row 3");
  key("ui files");
  const char *invalid[] = {
    "ui move", "ui move 4", "ui move 4 ", "ui move -1 14", "ui move 109 14",
    "ui move 1 13", "ui move 2 34", "ui move 1  20", "ui move 2 25 ",
    "ui move +9 20", "ui move 01 24", "ui move 4294967296 19", "ui move 20 20x",
    "ui  move 3 19", "ui move 21 24", "ui row", "ui row 0", "ui row 4",
    "ui row 7", "ui row 01", "ui row 2x", "ui row 1 ", "ui row  1"
  };
  for (unsigned i = 0; i < sizeof invalid / sizeof *invalid; ++i) ignored(invalid[i]);
  drag("ui move 0 14",0,14);
  // Row rectangles now start on the right nibble of the first byte.
  wide_move("ui next",1);
  wide_move("ui prev",1);
  memcpy(files,wide_frame,sizeof files);
  key("ui notes");
  drag("ui move 108 33",108,33);
  ignored("ui row 1");
  memcpy(notes,wide_frame,sizeof notes);
  key("ui system");
  drag("ui move 57 19",57,19);
  memcpy(system,wide_frame,sizeof system);
  key("ui notes");
  assert(!memcmp(notes,wide_frame,sizeof notes));
  key("ui system");
  assert(!memcmp(system,wide_frame,sizeof system));
  key("ui files");
  assert(!memcmp(files,wide_frame,sizeof files));
  key("ui toggle");
  ignored("ui desktop");
  ignored("ui switch");
  ignored("ui maximize");
  ignored("ui row 3");
  ignored("ui move 5 17");
  check(30,6,"Storage");
  key("ui toggle");
  assert(!memcmp(files,wide_frame,sizeof files));
  key("ui row 3");
  key("ui row 2");
  key("ui toggle");
  check(30,6,"/dev");
  check(30,22,"Device info only");
  key("ui toggle");
  key("ui back");
  key("ui row 1");
  key("ui row 1");
  wide_move("ui next",1);
  key("ui row 6");
  ignored("ui row 1");
  key("ui toggle");
  check(30,6,"Calendar.txt");
  check(30,9,"Events");
  key("ui toggle");
  key("ui back");
  wide_move("ui next",0);
  ignored("ui row 2");
  ignored("ui row 6");
  key("ui row 1");
  key("ui toggle");
  check(30,6,"log.txt");
  check(30,9,"Log");
  key("ui toggle");
  key("ui files");
  assert(!memcmp(files,wide_frame,sizeof files));
  unsigned before = serial_bytes;
  key("ui status");
  assert(serial_bytes - before == strlen("UI GUI Volumes /ram @0,14 [HD]\r\n"));
  before = serial_bytes;
  key("ui move 21 24");
  assert(serial_bytes - before == strlen("UI GUI Volumes /ram [HD]\r\n"));
  key("ui exit");
  ignored("ui desktop");
  ignored("ui switch");
  ignored("ui maximize");
  ignored("ui row 1");
  ignored("ui move 1 16");
  key("gui");
  key("ui system");
  assert(memcmp(system,wide_frame,sizeof system));
}

// Show Desktop leaves the landscape, the selected app and the tray on screen.
// The underlying window must not accept an old click or a navigation key.
static void show_desktop(unsigned app, const char *restore) {
  static uint8_t saved[sizeof wide_frame];
  memcpy(saved,wide_frame,sizeof saved);
  key("ui desktop");
  assert(video_wide_showing() && !cursor_on);
  assert(memcmp(saved+14*160,wide_frame+14*160,(146-14)*160));
  assert(color_at(wide_frame,309,172) == 11);
  assert(color_at(wide_frame,16+12*app,179) == 3);
  assert(color_at(wide_frame,18+12*app,179) == 11);
  ignored("ui maximize");
  ignored("ui move 7 21");
  ignored("ui row 1");
  ignored("ui prev");
  ignored("ui next");
  ignored("ui refresh");
  ignored("ui status");
  ignored("ui dump");
  key(restore);
  assert(video_wide_showing() && !memcmp(saved,wide_frame,sizeof saved));
}

// Traverse all three cards. Switching focus must not change the taskbar,
// the preview or any of the window coordinates underneath the switcher.
static void picker(unsigned focus, unsigned current) {
  static uint8_t saved[sizeof wide_frame], cycle[sizeof wide_frame];
  memcpy(saved,wide_frame,sizeof saved);
  key("ui switch");
  assert(video_wide_showing());
  assert(!memcmp(saved+146*160,wide_frame+146*160,34*160));
  memcpy(cycle,wide_frame,sizeof cycle);
  ignored("ui maximize");
  ignored("ui move 42 23");
  ignored("ui row 1");
  ignored("ui refresh");
  ignored("ui desktop");
  ignored("ui status");
  ignored("ui dump");
  for (unsigned step = 0; step < 3; ++step) {
    for (unsigned i = 0; i < 3; ++i) {
      unsigned x = 53 + 73*i;
      assert(color_at(wide_frame,x+4,57) == (i == focus ? 7 : 3));
      assert((color_at(wide_frame,x+58,65) == 11) == (i == current));
    }
    unsigned before = video_bytes;
    key(step == 0 ? "ui switch" : "ui next");
    assert(video_bytes > before && video_bytes - before < 3600);
    focus = (focus+1)%3;
    uint8_t partial[sizeof wide_frame];
    memcpy(partial,wide_frame,sizeof partial);
    key("gui");
    assert(!memcmp(partial,wide_frame,sizeof partial));
  }
  assert(!memcmp(cycle,wide_frame,sizeof cycle));
  key("ui back");
  assert(!memcmp(saved,wide_frame,sizeof saved));
}

static void expanded(void) {
  static uint8_t floating[sizeof wide_frame], full[sizeof wide_frame];
  memcpy(floating,wide_frame,sizeof floating);
  key("ui maximize");
  assert(video_wide_showing() && !cursor_on);
  assert(!memcmp(floating,wide_frame,14*160));
  assert(!memcmp(floating+146*160,wide_frame+146*160,34*160));
  assert(memcmp(floating,wide_frame,sizeof floating));
  assert(color_at(wide_frame,0,14) == 2 && color_at(wide_frame,319,145) == 1);
  memcpy(full,wide_frame,sizeof full);
  ignored("ui move 23 27");
  key("ui toggle");
  ignored("ui maximize");
  key("ui toggle");
  assert(!memcmp(full,wide_frame,sizeof full));
  key("ui maximize");
  assert(!memcmp(floating,wide_frame,sizeof floating));
}

static void switch_tasks(void) {
  static uint8_t saved[sizeof wide_frame];
  file("/ram/pages.txt","Page one\n2\n3\n4\n5\n6\n7\nPage two\n9");
  key("ui files");
  expanded();
  show_desktop(0,"ui back");
  key("ui move 9 28");
  key("ui row 1");
  key("ui row 1");
  key("ui next");
  key("tui");
  check(30,6,"pages.txt");
  check(30,9,"Page two");
  key("gui");
  expanded();
  show_desktop(0,"ui desktop");
  show_desktop(0,"ui files");
  memcpy(saved,wide_frame,sizeof saved);
  picker(2,0);
  key("ui switch");
  key("ui next");
  key("ui open");
  assert(!memcmp(saved,wide_frame,sizeof saved));
  key("ui desktop");
  picker(2,0);
  key("ui note Page two needs review");
  expanded();
  picker(0,1);
  check_panel(1,0);
  show_desktop(1,"ui open");
  assert(color_at(wide_frame,18,179) == 12);
  key("ui desktop");
  key("ui system");
  expanded();
  picker(1,2);
  check_panel(2,0);
  show_desktop(2,"ui system");
  assert(color_at(wide_frame,18,179) == 12);
  key("ui notes");
  key("ui files");
  assert(!memcmp(saved,wide_frame,sizeof saved));
  // Fast switching twice remembers the two apps, even with a moved preview.
  key("ui switch");
  key("ui open");
  check_panel(1,0);
  key("ui switch");
  key("ui open");
  assert(!memcmp(saved,wide_frame,sizeof saved));
  key("ui prev");
  key("tui");
  check(30,9,"Page one");
  key("ui notes");
  check(30,9,"Page two needs review");
  key("ui files");
  check(30,9,"Page one");
  key("ui back");
  key("gui");
  for (unsigned i = 0; i < UI_ROWS; ++i) key("ui next");
  expanded();
  key("ui maximize");
  assert(color_at(wide_frame,12,33+6*12) == 7);
  wide_move("ui next",1);  // Eighth slot, still on the same page.
  assert(color_at(wide_frame,12,33+7*12) == 7);
  wide_move("ui next",0);
  ignored("ui row 8");
  ignored("ui row 9");
  wide_move("ui prev",0);
  wide_move("ui prev",1);
  key("ui maximize");
  show_desktop(0,"ui desktop");
  memcpy(saved,wide_frame,sizeof saved);
  key("ui system");
  key("ui files");
  assert(!memcmp(saved,wide_frame,sizeof saved));
  wide_move("ui next",1);

  // Choosing the workspace, selector or shell drops the suspended view.
  const char *reset[] = {"ui home","ui menu","ui exit"};
  for (unsigned i = 0; i < sizeof reset / sizeof *reset; ++i) {
    key("ui notes");
    assert(color_at(wide_frame,18,179) == 12);
    key("ui desktop");
    key("ui switch");
    key(reset[i]);
    key("tui");
    key("ui files");
    check(30,6,"Storage");
    key("ui open");
    key("gui");
  }
}

static void snap_windows(void) {
  static uint8_t before[sizeof wide_frame], split[sizeof wide_frame];
  key("ui exit");
  key("gui");
  ignored("ui snap left");
  key("ui files");
  key("ui move 52 25");
  memcpy(before,wide_frame,sizeof before);
  const char *invalid[] = {"ui snap", "ui snap  left", "ui snap RIGHT",
                           "ui snap left ", "ui  snap right"};
  for (unsigned i = 0; i < sizeof invalid / sizeof *invalid; ++i) ignored(invalid[i]);
  key("ui snap left");
  ignored("ui move 20 20");
  expanded();
  key("ui snap right");
  wide_move("ui next",1);
  wide_move("ui prev",1);
  key("ui snap right");
  assert(!memcmp(before,wide_frame,sizeof before));
  key("ui snap left");
  key("ui row 1");
  key("ui note Keep this note beside the file");
  key("ui snap right");
  check_panel(1,0);
  assert(color_at(wide_frame,60,15) == 2 && color_at(wide_frame,220,15) == 3);
  key("ui files");
  check_panel(0,0);
  assert(color_at(wide_frame,60,15) == 3 && color_at(wide_frame,220,15) == 2);
  memcpy(split,wide_frame,sizeof split);
  for (unsigned i = 1; i < UI_MAX_ROWS; ++i) wide_move("ui next",1);
  assert(color_at(wide_frame,12,33+7*12) == 7);
  for (unsigned y = 14; y < 146; ++y)
    assert(!memcmp(split+160*y+80,wide_frame+160*y+80,80));
  key("ui snap right");
  assert(color_at(wide_frame,172,33+7*12) == 7);
  wide_move("ui next",0);
  ignored("ui row 8");
  for (unsigned i = 0; i < UI_MAX_ROWS; ++i) key("ui prev");
  key("ui snap left");
  assert(!memcmp(split,wide_frame,sizeof split));
  key("ui row 1");
  key("ui next");
  key("tui");
  ignored("ui snap right");
  check(30,9,"Page two");
  key("gui");
  memcpy(split,wide_frame,sizeof split);
  key("ui notes");
  for (unsigned y = 30; y < 146; ++y)
    assert(!memcmp(split+160*y,wide_frame+160*y,80));
  key("ui files");
  assert(!memcmp(split,wide_frame,sizeof split));
  key("ui desktop");
  ignored("ui snap right");
  key("ui desktop");
  key("ui switch");
  ignored("ui snap right");
  key("ui back");
  assert(!memcmp(split,wide_frame,sizeof split));
  key("ui system");
  key("ui snap left");
  assert(color_at(wide_frame,60,15) == 3 && color_at(wide_frame,220,15) == 2);
  key("ui files");
  key("ui back");
  key("ui back");
  assert(!memcmp(before,wide_frame,sizeof before));
}

static void program(const char *path) {
  int fd = fs_open(path,XOS_O_RDWR | XOS_O_CREAT | XOS_O_EXCL);
  assert(fd >= 3);
  ram_set_mode(fs_file(fd),0755);
  assert(!fs_close(fd));
}

// Match a complete field in video RAM, including trailing blanks.
static void wide_text(unsigned left, unsigned top, unsigned width, unsigned fg, unsigned bg,
                      const char *expected) {
  size_t length = strlen(expected);
  assert(length <= width);
  for (unsigned i = 0; i < width; ++i) {
    unsigned ch = i < length ? (unsigned)expected[i] : ' ';
    for (unsigned x = 0; x < 5; ++x) {
      for (unsigned y = 0; y < 7; ++y) {
        unsigned ink = (px_glyphs[ch-32][x] >> y) & 1 ? fg : bg;
        assert(color_at(wide_frame,left+6*i+x,top+y) == ink);
      }
    }
  }
}

static void output_row(unsigned row, const char *expected) {
  assert(row < 7);
  wide_text(34,46+9*row,42,14,0,expected);
}

static void ranked_apps(void) {
  // RAMFS lists these in reverse creation order. Mix all three ranks
  // with two names per rank, crossing the page boundary.
  const char *paths[] = {"/ram/bin/ID","/ram/bin/ID-a","/ram/bin/aid",
                         "/ram/bin/id","/ram/bin/id-z","/ram/bin/z-ID-id"};
  const char *expected[] = {"/ram/bin/id","/ram/bin/ID","/ram/bin/id-z",
                            "/ram/bin/ID-a","/ram/bin/z-ID-id","/ram/bin/aid"};
  const unsigned first[] = {0,0,0,0,2,1};  // Only the first ID in z-ID-id.
  for (unsigned i = 0; i < 6; ++i) program(paths[i]);
  key("ui apps");
  // Three built-ins plus six RAMFS names span three pages. Zoom in on
  // the selected row and ensure a page key moves exactly four places.
  ignored("ui first");
  ignored("ui pageup");
  key("ui pagedown");
  wide_text(57,66,UI_APP_NAME,15,3,"id-z");
  key("ui pagedown");
  wide_text(57,66,UI_APP_NAME,15,3,"ID");
  ignored("ui pagedown");
  ignored("ui last");
  key("ui first");
  wide_text(57,66,UI_APP_NAME,15,3,"Files");
  key("ui find iD");
  key("ui last");
  wide_text(57,84,UI_APP_NAME,15,3,"aid");
  key("ui pageup");
  wide_text(57,84,UI_APP_NAME,15,3,"ID");
  key("ui next");
  key("ui pagedown");  // From the third item, clamp to the sixth.
  wide_text(57,84,UI_APP_NAME,15,3,"aid");
  ignored("ui  first");
  ignored("ui pageup 1");
  key("ui first");
  wide_text(50,44,UI_APP_NAME,15,2,"iD");
  for (unsigned i = 0; i < 6; ++i) {
    for (unsigned row = 0; row < UI_APP_ROWS; ++row) {
      unsigned index = i/UI_APP_ROWS*UI_APP_ROWS + row;
      unsigned y = 61 + row*18 + 13;
      unsigned bg = index == i ? 3 : 1;
      unsigned left = index < 6 ? 57 + 6*first[index] : 0;
      // Two letters span 11 pixels. Check adjacent scanlines and empty rows too.
      for (unsigned x = 56; x <= 57 + 6*UI_APP_NAME; ++x) {
        unsigned ink = index < 6 && x >= left && x < left+11 ? 11 : bg;
        assert(color_at(wide_frame,x,y-1) == bg);
        assert(color_at(wide_frame,x,y) == ink);
        assert(color_at(wide_frame,x,y+1) == bg);
      }
    }
    key("ui open");
    wide_text(47,61,9+UI_APP_NAME,11,1,expected[i]);
    key("ui back");
    key("ui next");
  }
  key("ui find Z-id-ID");  // All seven letters and separators span 41 pixels.
  ignore_app_jumps();
  for (unsigned x = 56; x <= 57 + 6*UI_APP_NAME; ++x)
    assert(color_at(wide_frame,x,74) == (x >= 57 && x < 98 ? 11 : 3));
  key("ui find");
  for (unsigned row = 0; row < UI_APP_ROWS; ++row)
    for (unsigned x = 56; x <= 57 + 6*UI_APP_NAME; ++x)
      assert(color_at(wide_frame,x,61+row*18+13) == (row ? 1 : 3));
  key("ui back");
  assert(!launches);
  for (unsigned i = 0; i < 6; ++i) assert(!fs_remove(paths[i],0));
  puts("XILIANOS UI STABLE LAUNCHER RANKING PASS");
  puts("XILIANOS UI LAUNCHER UNDERLINE PASS");
  puts("XILIANOS UI LAUNCHER NAVIGATION PASS");
}

static void pinned_apps(void) {
  const char *paths[] = {"/ram/bin/Files","/ram/bin/id","/ram/bin/ID",
                         "/ram/bin/z-id","/ram/bin/id-z","/ram/bin/1234567890123456789012"};
  for (unsigned i = 0; i < 6; ++i) program(paths[i]);
  key("ui apps");
  ignored("ui pin Files");
  ignored("ui  pin");
  key("ui find Files");
  key("ui next");
  key("ui pin");
  // A built-in and a program of the same name have different identities.
  wide_text(187,26,3,10,1,"1/8");
  assert(color_at(wide_frame,191,69) == 1 && color_at(wide_frame,191,87) == 10);
  key("ui find");
  key("ui open");
  wide_text(47,61,9+UI_APP_NAME,11,1,paths[0]);
  ignored("ui pin");
  key("ui back");
  key("ui pin");  // Unpin and follow this executable back to page three.
  key("ui open");
  wide_text(47,61,9+UI_APP_NAME,11,1,paths[0]);
  key("ui back");

  key("ui find iD");
  key("ui next");
  key("ui pin");
  wide_text(57,66,UI_APP_NAME,14,1,"ID");
  wide_text(57,84,UI_APP_NAME,15,3,"id");
  assert(color_at(wide_frame,191,69) == 1 && color_at(wide_frame,191,87) == 10);
  key("ui last");
  key("ui pin");
  wide_text(57,120,UI_APP_NAME,15,3,"z-id");  // Still a substring, not an exact match.
  key("ui find missing");
  ignored("ui pin");
  key("ui find");  // Hidden pins survive filtering, in original discovery order.
  wide_text(57,66,UI_APP_NAME,15,3,"z-id");
  wide_text(57,84,UI_APP_NAME,14,1,"id");
  wide_text(187,26,3,10,1,"2/8");
  assert(!fs_remove(paths[3],0));
  key("ui pin");  // A vanished target cannot toggle its successor.
  wide_text(57,66,UI_APP_NAME,15,3,"id");
  wide_text(187,26,3,10,1,"1/8");
  int fd = fs_open(paths[1],XOS_O_RDWR);
  assert(fd >= 3);
  ram_set_mode(fs_file(fd),0644);
  assert(!fs_close(fd));
  key("ui refresh");
  wide_text(57,66,UI_APP_NAME,15,3,"Files");
  assert(color_at(wide_frame,191,69) == 3);
  fd = fs_open(paths[1],XOS_O_RDWR);
  assert(fd >= 3);
  ram_set_mode(fs_file(fd),0755);
  assert(!fs_close(fd));
  program(paths[3]);
  key("ui refresh");
  wide_text(57,66,UI_APP_NAME,15,3,"Files");  // No resurrected favorites.

  for (unsigned i = 0; i < 8; ++i) {
    key("ui pin");
    if (i == 3) {
      wide_text(57,120,UI_APP_NAME,15,3,"1234567890123456789012");
      assert(color_at(wide_frame,191,123) == 10);
    }
    key("ui next");
  }
  ignored("ui pin");  // The ninth item cannot displace a favorite.
  wide_text(187,26,3,10,1,"8/8");
  key("ui favorites");
  key("ui pagedown");
  wide_text(220,84,2,7,2,"5");
  wide_text(257,84,2,7,2,"8");
  key("ui favorites");
  wide_text(220,69,2,7,2,"5");
  wide_text(257,69,2,7,2,"9");
  for (unsigned i = 0; i < 8; ++i) {
    key("ui first");
    assert(color_at(wide_frame,191,69) == 10);
    key("ui pin");
  }
  key("ui back");
  assert(!launches);
  for (unsigned i = 0; i < 6; ++i) assert(!fs_remove(paths[i],0));
  puts("XILIANOS UI LAUNCHER FAVORITES PASS");
}

static void favorites_view(void) {
  const char *paths[] = {"/ram/bin/id","/ram/bin/id-x","/ram/bin/myid"};
  for (unsigned i = 0; i < 3; ++i) program(paths[i]);
  ignored("ui favorites");
  key("ui apps");
  ignored("ui  favorites");
  ignored("ui favorites now");
  key("ui last");
  key("ui favorites");
  wide_text(57,26,9,15,1,"Favorites");
  wide_text(117,26,3,10,1,"0/8");
  wide_text(154,26,7,11,3,"Tab All");
  wide_text(48,82,16,9,1,"No favorites yet");
  wide_text(48,98,20,13,1,"Tab All, then Insert");
  ignored("ui open");
  ignored("ui pick 1");
  ignored("ui launch");
  ignored("ui pin");
  ignore_app_jumps();
  key("ui favorites");  // Restore the last page, not the first row.
  wide_text(57,84,UI_APP_NAME,15,3,"id");
  key("ui find iD");
  key("ui last");
  key("ui pin");
  key("ui first");
  key("ui pin");
  key("ui next");
  key("ui favorites");  // Hidden prefix between pinned exact and substring.
  wide_text(50,44,UI_APP_NAME,15,2,"iD");
  wide_text(57,66,UI_APP_NAME,15,3,"id");
  wide_text(57,84,UI_APP_NAME,14,1,"myid");
  assert(color_at(wide_frame,69,92) == 11);
  key("ui favorites");
  wide_text(57,84,UI_APP_NAME,15,3,"id-x");
  key("ui favorites");
  key("ui next");
  key("ui refresh");
  wide_text(57,84,UI_APP_NAME,15,3,"myid");
  key("ui open");
  wide_text(47,61,9+UI_APP_NAME,11,1,paths[2]);
  ignored("ui favorites");
  key("ui back");
  wide_text(57,84,UI_APP_NAME,15,3,"myid");
  key("ui favorites");  // Follow the new selection in the full list.
  wide_text(57,102,UI_APP_NAME,15,3,"myid");
  key("ui favorites");
  key("ui find id-x");
  wide_text(48,82,21,9,1,"No matching favorites");
  ignored("ui open");
  key("ui find");
  wide_text(57,66,UI_APP_NAME,15,3,"myid");  // Discovery order restored.
  wide_text(57,84,UI_APP_NAME,14,1,"id");
  assert(!fs_remove(paths[2],0));
  key("ui pin");  // Do not unpin the successor when the file disappeared.
  wide_text(57,66,UI_APP_NAME,15,3,"id");
  wide_text(117,26,3,10,1,"1/8");
  key("ui pin");
  wide_text(48,82,16,9,1,"No favorites yet");
  ignored("ui open");
  key("ui favorites");
  wide_text(57,66,UI_APP_NAME,15,3,"id");
  key("ui favorites");
  key("ui back");
  key("ui apps");
  wide_text(57,26,12,15,1,"Applications");
  wide_text(57,66,UI_APP_NAME,15,3,"Files");
  key("ui back");
  assert(!launches);
  for (unsigned i = 0; i < 2; ++i) assert(!fs_remove(paths[i],0));
  puts("XILIANOS UI FAVORITES VIEW PASS");
}

static void reorder_favorites(void) {
  const char *upper = "/ram/bin/Files", *lower = "/ram/bin/files";
  program(upper);
  program(lower);
  ignored("ui pinup");
  key("ui apps");
  // Pin in reverse discovery order. A first move must swap visible neighbors.
  for (unsigned i = 0; i < 5; ++i) {
    key("ui last");
    key("ui pin");
  }
  ignored("ui pindown");  // All
  key("ui favorites");
  ignored("ui pinup");
  ignored("ui  pindown");
  ignored("ui pindown 2");
  wide_text(217,66,2,5,3,"Up");
  wide_text(255,66,4,11,3,"Down");
  key("ui last");
  ignored("ui pindown");
  key("ui pinup");  // Cross from page two to page one.
  wide_text(57,66,UI_APP_NAME,14,1,"Files");
  wide_text(57,84,UI_APP_NAME,14,1,"Notes");
  wide_text(57,102,UI_APP_NAME,14,1,"System");
  wide_text(57,120,UI_APP_NAME,15,3,"Files");
  key("ui open");
  wide_text(47,61,9+UI_APP_NAME,11,1,upper);
  ignored("ui pinup");
  key("ui back");
  key("ui pinup");
  key("ui refresh");
  wide_text(57,102,UI_APP_NAME,15,3,"Files");
  key("ui favorites");
  wide_text(57,102,UI_APP_NAME,15,3,"Files");
  key("ui favorites");
  key("ui find files");
  wide_text(57,84,UI_APP_NAME,14,1,"files");  // Matching keeps discovery order.
  ignored("ui pindown");
  key("ui next");
  ignored("ui pinup");
  key("ui find");
  key("ui pindown");
  wide_text(57,66,UI_APP_NAME,14,1,"Notes");
  wide_text(57,84,UI_APP_NAME,15,3,"Files");
  key("ui pin");  // Delete from the middle without moving the tail forward.
  wide_text(57,84,UI_APP_NAME,15,3,"Files");
  wide_text(57,102,UI_APP_NAME,14,1,"System");
  wide_text(57,120,UI_APP_NAME,14,1,"files");
  key("ui favorites");
  key("ui last");
  key("ui pin");  // A new favorite appends to the custom order.
  key("ui favorites");
  wide_text(220,84,2,7,2,"5");
  wide_text(57,66,UI_APP_NAME,15,3,"Files");
  assert(!fs_remove(lower,0));
  key("ui pinup");  // Prune stale neighbor only. Keep the built-in last.
  wide_text(57,120,UI_APP_NAME,15,3,"Files");
  wide_text(215,96,11,14,2,"Desktop app");
  for (unsigned i = 0; i < 4; ++i) key("ui pin");
  ignored("ui pindown");
  key("ui favorites");
  key("ui last");
  key("ui pin");
  key("ui next");
  key("ui pin");
  wide_text(57,66,UI_APP_NAME,15,3,"Files");  // Back to discovery order.
  key("ui pin");
  key("ui first");
  key("ui pin");
  key("ui back");
  assert(!launches && !fs_remove(upper,0));
  puts("XILIANOS UI FAVORITES ORDER PASS");
}

static void launch_test_app(void) {
  key("ui apps");
  key("ui find test-app");
  key("ui open");
  key("ui launch");
  assert(ui_active() && video_wide_showing());
}

static void recent_apps(void) {
  // Fill both pages, evict the least recently used entry, then move a
  // previous launch to the head. Cancellation never changes this order.
  const char *names[] = {"drop","id","id-mid","z-Id","Five","Six","Seven","Eight","Nine"};
  char paths[9][32];
  for (unsigned i = 0; i < 9; ++i) {
    char query[32];
    snprintf(paths[i],sizeof paths[i],"/ram/bin/%s",names[i]);
    snprintf(query,sizeof query,"ui find %s",names[i]);
    program(paths[i]);
    key("ui apps");
    key(query);
    key("ui open");
    recent_program = paths[i];
    key("ui launch");
    assert(!recent_program);
    key("ui back");
  }
  key("ui apps");
  key("ui recent");
  wide_text(57,26,6,15,1,"Recent");
  wide_text(101,26,3,11,1,"8/8");
  wide_text(145,26,10,11,3,"Ctrl+R All");
  ignored("ui pindown");
  wide_text(206,66,13,7,3,"Del Clear all");
  wide_text(209,44,12,13,2,"Clear filter");
  wide_text(57,66,UI_APP_NAME,15,3,"Nine");
  key("ui last");
  wide_text(57,120,UI_APP_NAME,15,3,"id");
  key("ui find drop");
  wide_text(48,82,17,9,1,"No recent matches");
  ignored("ui open");
  ignored("ui forget");
  ignored("ui forget all");
  key("ui find iD");  // Filter the timeline without promoting exact hits.
  wide_text(57,66,UI_APP_NAME,15,3,"z-Id");
  wide_text(57,84,UI_APP_NAME,14,1,"id-mid");
  wide_text(57,102,UI_APP_NAME,14,1,"id");
  assert(color_at(wide_frame,69,74) == 11);
  key("ui last");
  key("ui pin");
  wide_text(57,102,UI_APP_NAME,15,3,"id");
  assert(color_at(wide_frame,191,105) == 10);
  static uint8_t filtered[sizeof wide_frame];
  memcpy(filtered,wide_frame,sizeof filtered);
  ignored("ui forget all");
  ignored("ui  forget");
  ignored("ui forget now");
  key("ui forget");
  wide_text(68,43,18,15,1,"Clear recent apps?");
  wide_text(197,61,1,15,1,"8");  // The whole list, even with only three matches.
  wide_text(207,105,11,0,7,"Y Clear all");
  const char *reject[] = {"ui forget","ui  forget all","ui forget  all","ui forget all ",
                          "ui open","ui launch","ui pick 1","ui find","ui pin","ui favorites",
                          "ui recent","ui refresh","ui next","ui output","ui toggle","ui switch"};
  for (unsigned i = 0; i < sizeof reject / sizeof *reject; ++i) ignored(reject[i]);
  ignore_app_jumps();
  key("ui back");
  assert(!memcmp(filtered,wide_frame,sizeof filtered));
  key("ui open");
  ignored("ui forget");
  ignored("ui forget all");
  ignored("ui recent");
  key("ui back");
  key("ui refresh");
  wide_text(57,102,UI_APP_NAME,15,3,"id");
  key("ui open");
  recent_program = paths[1];
  key("ui launch");
  assert(!recent_program);
  key("ui back");
  key("ui apps");
  key("ui recent");
  wide_text(57,66,UI_APP_NAME,15,3,"id");
  key("ui pin");
  assert(!fs_remove(paths[4],0));
  int fd = fs_open(paths[5],XOS_O_RDWR);
  assert(fd >= 3);
  ram_set_mode(fs_file(fd),0644);
  assert(!fs_close(fd));
  key("ui refresh");
  wide_text(101,26,3,11,1,"6/8");
  wide_text(57,66,UI_APP_NAME,15,3,"id");
  wide_text(57,84,UI_APP_NAME,14,1,"Nine");
  wide_text(57,102,UI_APP_NAME,14,1,"Eight");
  wide_text(57,120,UI_APP_NAME,14,1,"Seven");
  key("ui pin");
  key("ui find Nine");
  key("ui forget");
  key("ui forget all");
  ignored("ui forget");
  ignored("ui forget all");
  wide_text(101,26,3,11,1,"0/8");
  wide_text(50,44,UI_APP_NAME,15,2,"Nine");
  wide_text(48,82,14,9,1,"No recent apps");
  key("ui find");
  wide_text(48,82,14,9,1,"No recent apps");
  key("ui favorites");
  ignored("ui forget");
  ignored("ui forget all");
  wide_text(57,66,UI_APP_NAME,15,3,"id");
  assert(color_at(wide_frame,191,69) == 10);
  key("ui pin");
  key("ui favorites");
  ignored("ui forget");
  ignored("ui forget all");
  key("ui find Nine");
  key("ui open");
  recent_program = paths[8];
  key("ui launch");
  assert(!recent_program);
  key("ui back");
  key("ui apps");
  key("ui recent");
  wide_text(101,26,3,11,1,"1/8");
  wide_text(57,66,UI_APP_NAME,15,3,"Nine");
  puts("XILIANOS UI CLEAR RECENT PASS");
  for (unsigned i = 0; i < 9; ++i) if (i != 4) assert(!fs_remove(paths[i],0));
  key("ui refresh");
  wide_text(48,82,14,9,1,"No recent apps");
  key("ui back");
  puts("XILIANOS UI RECENT APPS PASS");
}

static void reviewed_args(void) {
  const char *path = "/ram/bin/1234567890123456789012";
  program(path);
  ignored("ui args -f /ram/pm.conf");
  key("ui apps");
  key("ui find 1234567890123456789012");
  ignored("ui args -f /ram/pm.conf");
  key("ui open");
  wide_text(143,105,8,0,13,"F11 Args");
  const char *bad[] = {"ui args ?", "ui args ", "ui args  -f", "ui args -f ",
                       "ui args a  b", "ui  args -x", "ui args a b c d e f g h",
                       "ui args 1234567890123456789012345678901",
                       "ui args a;b", "ui args a\nb", "ui args \"a b\""};
  for (unsigned i = 0; i < sizeof bad / sizeof *bad; ++i) {
    key("ui args -f /ram/pm.conf");
    wide_text(83,75,30,14,1,"-f /ram/pm.conf");
    key(bad[i]);
    wide_text(47,75,36,8,1,"Invalid arguments. Edit or clear.");
    wide_text(216,105,7,6,2,"Blocked");
    ignored("ui launch");
  }
  key("ui args");
  wide_text(47,75,24,14,1,"Runs once. No arguments.");
  key("ui args -w 4 /ram/pm.conf");
  ignored("ui open");
  ignored("ui launch -w");
  key("ui back");
  key("ui open");
  wide_text(47,75,24,14,1,"Runs once. No arguments.");
  key("ui args 1 2 3 4 5 6 123456789012345678");
  wide_text(83,75,30,14,1,"1 2 3 4 5 6 123456789012345678");
  recent_program = "/ram/bin/1234567890123456789012 1 2 3 4 5 6 123456789012345678";
  key("ui launch");
  assert(!recent_program);
  ignored("ui args -x");
  key("ui back");
  key("ui apps");
  key("ui recent");
  key("ui open");
  recent_program = path;
  key("ui launch");
  assert(!recent_program);
  key("ui back");
  assert(!fs_remove(path,0));
  puts("XILIANOS UI REVIEWED ARGUMENTS PASS");
}

static void applications(void) {
  static uint8_t previous[sizeof wide_frame], review[sizeof wide_frame];
  assert(!fs_mkdir("/ram/bin"));
  ranked_apps();
  pinned_apps();
  favorites_view();
  reorder_favorites();
  program("/ram/bin/test-app");
  program("/ram/bin/unsafe name");
  program("/ram/bin/12345678901234567890123");
  file("/ram/bin/unmarked","data");
  key("ui files");
  key("ui row 1");
  key("ui snap left");
  memcpy(previous,wide_frame,sizeof previous);
  ignored("ui pin");
  ignored("ui recent");
  ignore_app_jumps();
  key("ui apps");
  key("ui prev");
  assert(color_at(wide_frame,31,119) == 7);  // Exactly one eligible ELF.
  key("ui open");
  memcpy(review,wide_frame,sizeof review);
  ignore_app_jumps();
  const char *invalid[] = {"ui launch test-app","ui  launch","ui open","ui pick 1",
                           "ui find Files","ui switch","ui next","ui note wrong"};
  for (unsigned i = 0; i < sizeof invalid / sizeof *invalid; ++i) ignored(invalid[i]);
  assert(!memcmp(review,wide_frame,sizeof review) && !launches);
  key("ui back");
  ignored("ui launch");
  ignored("ui  recent");
  ignored("ui recent now");
  key("ui recent");
  wide_text(48,82,14,9,1,"No recent apps");
  ignored("ui pick 1");
  ignored("ui pin");
  key("ui recent");
  key("ui back");
  assert(!memcmp(previous,wide_frame,sizeof previous));
  key("ui apps");
  key("ui find FILE");
  key("ui pick 1");
  assert(!memcmp(previous,wide_frame,sizeof previous));
  key("ui apps");
  key("ui find missing");
  ignore_app_jumps();
  ignored("ui open");
  ignored("ui find ../");
  ignored("ui find test-app x");
  ignored("ui find 12345678901234567890123");
  key("ui find St-a");
  key("ui open");
  assert(!memcmp(review,wide_frame,sizeof review));
  key("ui args -w 4 /ram/pm.conf");
  assert(!fs_remove("/ram/bin/test-app",0));
  key("ui launch");  // Recheck before leaving the desktop.
  assert(!launches && ui_active());
  ignored("ui open");
  program("/ram/bin/test-app");
  key("ui refresh");
  key("ui open");
  key("ui launch");
  assert(launches == 1 && ui_active());
  output_row(0,"Loader rejected image");
  ignored("ui recent");
  ignored("ui pin");
  ignored("ui favorites");
  ignore_app_jumps();
  output_row(1,"");
  ignored("ui launch");
  ignored("ui output");
  key("ui open");
  assert(!memcmp(previous,wide_frame,sizeof previous));
  key("ui output");
  output_row(0,"Loader rejected image");
  key("ui back");
  assert(launches == 1);
  key("ui apps");
  key("ui recent");
  wide_text(101,26,3,11,1,"1/8");  // Only Files. The executable was rejected.
  wide_text(57,66,UI_APP_NAME,15,3,"Files");
  key("ui back");
  launch_test_app();
  ignored("ui prev");
  ignored("ui next");
  output_row(0,"AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA");
  output_row(1,"");
  output_row(2,"B   C.[2J");
  output_row(3,"DDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDD");
  output_row(4,"D");
  output_row(5,"End");
  output_row(6,"Exit 2");
  key("ui open");
  launch_test_app();
  ignored("ui next");
  output_row(0,"row 38");
  output_row(6,"row 44");
  for (unsigned i = 0; i < 5; ++i) key("ui prev");
  ignored("ui prev");
  output_row(0,"row 03");
  output_row(6,"row 09");
  key("ui next");
  output_row(0,"row 10");
  key("ui open");
  con_puts("Outside the program\r\n");
  key("ui output");
  output_row(0,"row 10");
  key("ui back");
  assert(launches == 3 && !memcmp(previous,wide_frame,sizeof previous));
  launch_test_app();  // No output. A previous result must not leak.
  output_row(1,"");
  ignored("ui prev");
  key("ui exit");
  key("gui");
  ignored("ui output");
  assert(launches == 4);
  key("ui apps");
  key("ui recent");
  wide_text(101,26,3,11,1,"2/8");
  wide_text(57,66,UI_APP_NAME,14,1,"test-app");
  wide_text(57,84,UI_APP_NAME,15,3,"Files");
  key("ui back");
  recent_apps();
  reviewed_args();
}

static void resized_preview(void) {
  file("/ram/a","a");
  key("ui files");
  key("ui row 1");
  resize_to = 1025;
  launch_test_app();
  key("ui open");
  key("tui");
  check(37,9,"a");
  check(37,22,"1 ");  // The listing still shows the previous snapshot.
  key("ui open");
  check(30,9,"AAAA");
  check(30,19,"Preview truncated");
  key("ui back");
  check(37,22,"1025");
  key("gui");
  resize_to = 3;
  launch_test_app();
  key("ui back");
  key("tui");
  check(37,22,"1025");
  key("ui open");
  check(30,9,"zzz ");
  check(30,19,"                 ");
  key("gui");
  resize_to = 1025;
  launch_test_app();
  key("ui open");
  key("tui");
  check(30,9,"zzz ");  // An already open preview keeps its original bytes.
  check(30,19,"                 ");
  key("ui back");
  check(37,22,"1025");
  resize_to = 0;
}

static void wide_graphics(const char *dir) {
  set_board(3);
  console_init();
  ui_boot(note);
  assert(video_wide() && !video_showing());
  check(4,6,"CHOOSE A VIEW");
  ignored("ui switch");
  key("2");
  assert(video_bytes == sizeof wide_frame);
  wide_save(dir,"home");
  // The Home reference includes capacity. Only app views show usage.
  uint8_t home_tray[7*160], app_tray[7*160];
  memcpy(home_tray,wide_frame+172*160,sizeof home_tray);
  unsigned before = serial_bytes;
  key("ui dump");
  assert(serial_bytes - before == strlen("XOSRAM1 W\r\n") + 180*(320+2) +
                                  strlen("END 00000000\r\n"));
  assert(video_bytes == sizeof wide_frame && video_wide_showing());
  check_panel(0,1);
  picker(0,3);
  for (unsigned i = 0; i < 4; ++i) {
    wide_move("ui next",1);
    check_panel((i+1)%4,1);
    if (i == 2) picker(0,3);  // Shell is deliberately absent from the cards.
  }
  key("ui open");
  check_panel(0,0);
  memcpy(app_tray,wide_frame+172*160,sizeof app_tray);
  for (unsigned i = 0; i < 3; ++i) wide_move("ui prev",1);

  // Use a fresh subfolder. The earlier tests left ten entries at /ram.
  assert(!fs_mkdir("/ram/Desktop"));
  file("/ram/Desktop/log.txt","Log");
  file("/ram/Desktop/Calendar.txt","Events");
  file("/ram/Desktop/Notes.txt","Notes");
  file("/ram/Desktop/Sketch.txt","Design");
  assert(!fs_mkdir("/ram/Desktop/Projects"));
  assert(!fs_mkdir("/ram/Desktop/Documents"));
  file("/ram/Desktop/Welcome.txt","Hello, Cyrene!");
  key("ui open");
  key("ui open");
  wide_save(dir,"files");
  // Look only inside the usage field after adding five data blocks.
  int changed = 0;
  for (unsigned y = 0; y < 7; ++y)
    changed |= memcmp(app_tray+y*160+138,wide_frame+(172+y)*160+138,12);
  assert(changed);
  key("ui toggle");
  check(30,6,"/ram/Desktop");
  check(37,9,"Welcome.txt");
  key("ui toggle");
  for (unsigned i = 1; i <= 7; ++i) wide_move("ui next",i < UI_ROWS);
  key("ui open");
  assert(video_wide_showing());
  key("ui toggle");
  check(30,9,"Hello, Cyrene!");
  key("ui toggle");
  key("ui home");
  assert(!memcmp(home_tray,wide_frame+172*160,sizeof home_tray));
  wide_move("ui next",1);
  key("ui open");
  key("ui note Meet me by the lake at sunset.");
  check_panel(1,0);
  wide_save(dir,"notes");
  key("ui toggle");
  check(30,9,"Meet me by the lake at");
  check(30,10,"sunset.");
  key("ui toggle");
  key("ui back");
  wide_move("ui next",1);
  key("ui open");
  check_panel(2,0);
  wide_save(dir,"system");
  key("ui files");
  key("ui toggle");
  check(30,6,"Storage");
  key("ui toggle");
  key("ui notes");
  key("ui toggle");
  check(30,9,"Meet me by the lake at");
  key("ui toggle");
  key("ui system");
  key("ui toggle");
  check(30,6,"System");
  check(47,21,"Not staged");
  assert(!fs_mkdir("/ram/bin"));
  int pm = fs_open(XOS_PACMAN_PATH, XOS_O_RDWR | XOS_O_CREAT | XOS_O_EXCL);
  assert(pm >= 3 && !ram_executable(XOS_PACMAN_PATH));
  ram_set_mode(fs_file(pm),0755);
  assert(!fs_close(pm) && ram_executable(XOS_PACMAN_PATH));
  key("ui system");
  check(47,21,XOS_PACMAN_PATH);
  key("ui toggle");
  static uint8_t staged[sizeof wide_frame];
  memcpy(staged,wide_frame,sizeof staged);
  assert(!fs_remove(XOS_PACMAN_PATH,0) && !fs_remove("/ram/bin",1));
  key("ui system");
  assert(memcmp(staged,wide_frame,sizeof staged));
  wide_windows();
  switch_tasks();
  snap_windows();
  applications();
  resized_preview();
  key("ui exit");
  assert(!ui_active() && !video_showing() && cursor_on);
}

int main(int argc, char **argv) {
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
  unsigned attempts = sd_opens;
  key("ui notes");
  key("ui files");
  check(30,22,"Cannot open folder");
  assert(attempts && sd_opens == attempts);
  key("ui refresh");
  assert(sd_opens == attempts+1);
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
  wide_graphics(argc > 1 ? argv[1] : NULL);
  puts("XILIANOS UI PASS");
  return 0;
}
