// SPDX-License-Identifier: GPL-3.0-only
// Native libc example. Run "run :fb", then "fb show" to revisit the image.
#include <fcntl.h>
#include <unistd.h>
#include <sys/ioctl.h>
#include <sys/stat.h>
#include <errno.h>
#include <stdio.h>
#include "fb.h"

static uint8_t frame[120][160];
#define CHECK(expr) do { if (!(expr)) return __LINE__; } while (0)

static unsigned distance(unsigned a, unsigned b) { return a > b ? a - b : b - a; }

// Centered package, traces and a two-tone X. One byte per pixel, no FPU.
static uint8_t pixel(unsigned x, unsigned y) {
  unsigned dx = distance(x, 80), dy = distance(y, 60);
  unsigned edge = dx > dy ? dx : dy;
  unsigned lane = dx > dy ? dy : dx;
  if (edge <= 28) {
    if (edge == 28) return 0x7f;
    if (edge == 26) return 0x0e;
    if (edge <= 16 && edge - lane < 5) return (x >= 80) == (y >= 60) ? 0x3f : 0xff;
    if (distance(x, 59) < 2 && distance(y, 39) < 2) return 0xfc;
    return 0x01;
  }
  if (lane <= 22 && (lane & 3) <= 1) {
    unsigned end = 42 + ((lane & 28) >> 1);
    if (edge < 34) return 0xb6;
    if (edge == end || edge + 1 == end) return 0x3f;
    if (edge < end && (lane & 1) == 0) return 0x12;
  }
  if ((dx & 7) == 0 && (dy & 7) == 0) return 0x0e;
  return (y >> 5) < 2 ? 0x05 : 0x01;
}

int main(void) {
  struct stat st;
  struct fb_fix_screeninfo fix;
  struct fb_var_screeninfo var;
  int fd = open("/dev/fb0", O_RDWR);
  if (fd < 0 && errno == ENODEV) { puts("Video unavailable"); return 1; }
  CHECK(fd >= 3 && stat("/dev/fb0", &st) == 0 && S_ISCHR(st.st_mode));
  CHECK(st.st_size == sizeof frame);
  CHECK(ioctl(fd, FBIOGET_VSCREENINFO, &var) == 0);
  CHECK(ioctl(fd, FBIOGET_FSCREENINFO, &fix) == 0);
  CHECK(var.xres == 160 && var.yres == 120 && var.bits_per_pixel == 8);
  CHECK(var.red.offset == 5 && var.green.offset == 2 && !var.blue.offset);
  CHECK(fix.line_length == sizeof frame[0] && fix.smem_len == sizeof frame);
  for (unsigned y = 0; y < var.yres; ++y)
    for (unsigned x = 0; x < var.xres; ++x) frame[y][x] = pixel(x, y);
  CHECK(write(fd, frame, sizeof frame) == sizeof frame);
  CHECK(lseek(fd, 60 * 160 + 80, SEEK_SET) == 9680);
  uint8_t center;
  CHECK(read(fd, &center, 1) == 1 && center == 0x3f);
  CHECK(close(fd) == 0);
  puts("libc fb0 OK - use fb show");
  return 0;
}
