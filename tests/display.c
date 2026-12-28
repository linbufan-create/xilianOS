// SPDX-License-Identifier: GPL-3.0-only
// Host VFS, fbdev and terminal regression. No access to physical devices.
#include <assert.h>
#include <stdio.h>
#include <string.h>
#include "../kernel/vfs.h"
#include "../kernel/linux_fs.h"
#include "../kernel/console.h"
#include "../kernel/video.h"
#include "../apps/fb.h"

extern void set_board(unsigned version);
extern unsigned serial_bytes, video_bytes, cursor_on;
extern int stalled, no_sample;
const struct fs_ops fat_ops = {0};

static unsigned word(const uint8_t *p) {
  unsigned v;
  memcpy(&v, p, 4);
  return v;
}
static void start(unsigned version) {
  set_board(version);
  console_init();
  assert(video_type() == (int)version);
}

static char output[16];
static unsigned received;
static void collect(char c) {
  assert(received < sizeof output);
  output[received++] = c;
}

static void prompt(void) {
  start(0);
  console_capture(collect);
  con_puts("a");
  console_read_prompt();
  con_puts("read> b");
  console_capture(NULL);
  con_putc('c');
  assert(serial_bytes == 16 && received == 8 && !memcmp(output, "aread> b", 8));
}

static void fallback(void) {
  start(0);
  con_puts("serial");
  assert(serial_bytes == 6 && video_graphics(1) == -19);
  assert(fs_open("/dev/fb0", 0) == -19 && fs_open("/dev/console", 1) == -19);
  int fd = fs_open("/dev", XOS_O_DIRECTORY);
  struct xos_dirent ent;
  assert(fd == 3);
  const char *names[] = {"null", "zero", "full"};
  for (unsigned i = 0; i < 3; ++i) {
    assert(fs_getdents(fd, &ent) == 1);
    assert(ent.type == XOS_DT_CHR && !strcmp(ent.name, names[i]));
  }
  assert(!fs_getdents(fd, &ent) && !fs_close(fd));
  start(1);
  uint8_t b;
  assert(!screen_at(1, 1) && !screen_color(5, 3));
  assert(fs_open("/dev/console", 1) == -19);
  assert(fb_write(99, "a", 1) == 1 && video_bytes == 19200 && video_showing());
  assert(fb_write(0, "b", 1) == 1 && video_bytes == 38400 && !video_pixel(99, &b));
  assert(fb_read(99, &b, 1) == 1 && b == 'a');
  video_shutdown();
  assert(!video_type());
  set_board(2);
  stalled = 1;
  console_init();
  assert(video_type() == VIDEO_MIRROR);
  con_putc('a');
  assert(serial_bytes == 1);
}

static void terminal(void) {
  start(2);
  assert(screen_at(79, 0) && !screen_at(80, 0) && !screen_at(0, 30));
  assert(!screen_color(16, 0) && !screen_color(0, 16));
  screen_puts("A\r\nB");
  assert(video_cell(79, 0, 'A', 7) && video_cell(0, 1, 'B', 7));
  screen_at(79, 1);
  screen_puts("CD\bE");
  assert(video_cell(79, 1, 'C', 7) && video_cell(0, 2, 'E', 7));
  screen_puts("\033[2J\033[30;80H\033[93;101mX");
  assert(video_cell(79, 29, 'X', 0x9b));
  screen_puts("Y");
  assert(video_cell(79, 28, 'X', 0x9b) && video_cell(0, 29, 'Y', 0x9b));
  assert(video_cell(79, 29, ' ', 0x9b));
  screen_puts("\033[0m\033[Habc\033[2D\033[Kz");
  assert(video_cell(0, 0, 'a', 7) && video_cell(1, 0, 'z', 7) && video_cell(2, 0, ' ', 7));
  screen_puts("\r\tA\033[999999999999999;1HB\033[1;1;1;1;1;1;1;1;1HC");
  assert(video_cell(8, 0, 'A', 7) && video_cell(9, 0, 'B', 7) && video_cell(10, 0, 'C', 7));
  int fd = fs_open("/dev/console", XOS_O_WRONLY);
  assert(fd == 3 && fs_lseek(fd, 0, 0) == -29);
  assert(fs_write(fd, "\033[?25l\033[", 8) == 8 && !cursor_on);
  assert(fs_write(fd, "34mQ", 4) == 4 && video_cell(11, 0, 'Q', 4));
  assert(!fs_close(fd) && serial_bytes == 0);
  screen_puts("\033[");
  console_resume();
  con_putc('R');
  assert(serial_bytes == 1 && cursor_on && video_cell(12, 0, 'R', 7));
  screen_color(14, 4);
  console_suspend();
  screen_puts("\033[0;1;31mB\033[22mN");
  assert(video_cell(13, 0, 'B', 9) && video_cell(14, 0, 'N', 1));
  console_resume();
  screen_putc('C');
  assert(video_cell(15, 0, 'C', 0x4e));
  screen_color(7, 0);
  no_sample = 1;
  assert(!video_cell(12, 0, 'R', 7));
  screen_puts("\033[9999;9999H\033[9999A\033[9999D!");
  no_sample = 0;
  assert(video_cell(0, 0, '!', 7));
}

static void files(void) {
  static uint8_t expected[FB_SIZE], actual[FB_SIZE];
  struct xos_stat st;
  assert(xos_dev_path("/dev") && !xos_dev_path("/device") && !xos_dev_path("dev"));
  assert(fs_open("/dev", 0) == -21 && fs_open("/dev/fb0/", 0) == -20);
  assert(fs_open("/dev/fb0", XOS_O_DIRECTORY) == -20);
  assert(fs_open("/dev/unknown", 0) == -2);
  assert(fs_open("/dev/console", 0) == -13);
  assert(fs_open("/dev/fb0", XOS_O_CREAT | 2) == -22);
  assert(fs_open("/dev/fb0", XOS_O_TRUNC | 1) == -22);
  assert(fs_open("/dev/fb0", XOS_O_APPEND | 2) == -22);
  assert(fs_remove("/dev/fb0", 0) == -30 && fs_mkdir("/dev/work") == -30);
  assert(!fs_stat("/dev//fb0", &st) && st.type == XOS_DT_CHR && st.size == FB_SIZE);
  int fd = fs_open("/dev/fb0", XOS_O_RDWR);
  assert(fd == 3 && !video_showing());
  assert(fs_read(fd, actual, FB_SIZE) == FB_SIZE && !memcmp(expected, actual, FB_SIZE));
  assert(fs_write(fd, "Y", 1) == -28 && !fs_write(fd, "Z", 0));
  assert(fs_lseek(fd, -1, 0) == -22 && fs_lseek(fd, 1, 2) == -22);
  assert(fs_lseek(fd, 0, 1) == FB_SIZE);
  assert(fs_lseek(fd, 173, 0) == 173 && fs_write(fd, "x", 1) == 1);
  assert(video_bytes == FB_SIZE && video_showing());
  expected[173] = 'x';
  unsigned total = FB_SIZE;
  for (unsigned i = 0; i < 1024; ++i) {
    unsigned offset = i * 1759u % FB_SIZE, len = (i % 255) + 1;
    assert(fs_lseek(fd, offset, 0) == (int)offset);
    memset(actual, i, len);
    int n = fs_write(fd, actual, len);
    assert(n == (int)(len < FB_SIZE - offset ? len : FB_SIZE - offset));
    memset(expected + offset, i, n);
    total += n;
  }
  assert(video_bytes == total);
  for (unsigned i = 0; i < FB_SIZE; ++i) {
    uint8_t p;
    assert(video_pixel(i, &p) && p == expected[i]);
  }
  assert(!fs_close(fd));
  fd = fs_open("/dev/fb0", 0);
  assert(fs_read(fd, actual, FB_SIZE) == FB_SIZE && !memcmp(actual, expected, FB_SIZE));
  assert(!fs_read(fd, actual, 1) && fs_write(fd, actual, 1) == -9);
  fs_cleanup();
  console_resume();
  assert(!video_showing() && !fs_active(fd));
}

static void descriptors(void) {
  uint8_t data[256], *p = data + 1;
  linux_fd_begin();
  int fd = linux_open("/dev", 0, 0);
  assert(fd == 3 && linux_dents(fd, p, 1, 1) == -22);
  int n = linux_dents(fd, p, 240, 1);
  assert(n == 24 + 24 + 24 + 32 + 24 * 3);
  assert(p[48+18] == 2 && !strcmp((char *)p+48+19, "fb0"));
  assert(p[72+18] == 2 && !strcmp((char *)p+72+19, "console"));
  assert(p[104+18] == 2 && !strcmp((char *)p+104+19, "null"));
  assert(p[128+18] == 2 && !strcmp((char *)p+128+19, "zero"));
  assert(p[152+18] == 2 && !strcmp((char *)p+152+19, "full"));
  unsigned fb = word(p + 48);
  assert(!linux_dents(fd, p, 240, 1));
  assert(!linux_seek(fd, 0, 0) && linux_dents(fd, p, 240, 0) == 116);
  assert(p[83] == 2 && !strcmp((char *)p+78, "null"));
  assert(p[99] == 2 && !strcmp((char *)p+94, "zero"));
  assert(p[115] == 2 && !strcmp((char *)p+110, "full"));
  assert(!linux_close(fd) && !linux_stat("/dev/fb0", 0, p, 1));
  assert(word(p+12) == fb && word(p+32) == 0x1d00 && word(p+44) == FB_SIZE);
  fd = linux_open("/dev/fb0", 2, 0);
  int dup = linux_dup(fd, 0, 0, 41);
  assert(dup == 4 && linux_fcntl(dup, 4, XOS_O_APPEND) == -22);
  assert(linux_fcntl(fd, 3, 0) == 2 && linux_seek(dup, 42, 0) == 42);
  assert(linux_seek(fd, 0, 1) == 42 && !linux_close(fd));
  assert(!linux_stat(NULL, dup, p, 0) && word(p+4) == fb && word(p+16) == 0x1d00);
  assert(!linux_close(dup));
  assert(fb_query_size(FBIOGET_FSCREENINFO) == 68 && fb_query_size(FBIOGET_VSCREENINFO) == 160);
  memset(data, 0xaa, sizeof data);
  assert(!fb_query(FBIOGET_FSCREENINFO, p) && data[0] == 0xaa && p[68] == 0xaa);
  assert(word(p+20) == FB_SIZE && !word(p+16) && word(p+44) == 160 && !word(p+64));
  assert(!fb_query(FBIOGET_VSCREENINFO, p) && p[160] == 0xaa && !word(p+156));
  assert(word(p) == 160 && word(p+4) == 120 && word(p+24) == 8 && word(p+32) == 5);
  assert(fb_query(0, p) == -25);
}

int main(void) {
  prompt();
  fallback();
  terminal();
  files();
  descriptors();
  puts("DISPLAY PASS: fallback, ANSI, devfs, 1024 partial writes, 19200 pixels, i386");
  return 0;
}
