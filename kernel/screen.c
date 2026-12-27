// SPDX-License-Identifier: GPL-3.0-only
// Interactive screen commands. Tests compare against the FPGA RAM read port.
#include "console.h"
#include "video.h"
#include "fs.h"
#include "elf32.h"
#include "tn20.h"

static const char *word(const char *p, const char *name) {
  while (*name && *p == *name) { ++p; ++name; }
  if (*name || (*p && *p != ' ')) return 0;
  while (*p == ' ') ++p;
  return p;
}
static int equal(const char *p, const char *name) {
  const char *s = word(p, name);
  return s && !*s;
}
static int pair(const char *p, unsigned *a, unsigned *b) {
  unsigned values[2];
  for (unsigned i = 0; i < 2; ++i) {
    if (*p < '0' || *p > '9') return 0;
    unsigned v = 0;
    do {
      v = v * 10 + *p++ - '0';
      if (v > 255) return 0;
    } while (*p >= '0' && *p <= '9');
    values[i] = v;
    if (*p && *p != ' ') return 0;
    while (*p == ' ') ++p;
  }
  *a = values[0];
  *b = values[1];
  return !*p;
}

static int check_text(void) {
  screen_color(7, 0);
  screen_clear();
  if (!video_cell(79, 29, ' ', 7)) return 0;
  screen_puts("\033[2;3H\033[91;44mA");
  if (!video_cell(2, 1, 'A', 0x49) || !video_cell(1, 1, ' ', 7)) return 0;
  screen_at(79, 29);
  screen_puts("Z\r\n");
  if (!video_cell(2, 0, 'A', 0x49) || !video_cell(79, 28, 'Z', 0x49) ||
      !video_cell(79, 29, ' ', 0x49)) return 0;
  screen_puts("\033[0m\033[2JX\tY");
  return video_cell(0, 0, 'X', 7) && video_cell(8, 0, 'Y', 7) &&
         video_cell(79, 28, ' ', 7);
}

static void text_demo(void) {
  video_graphics(0);
  screen_color(7, 0);
  screen_clear();
  screen_puts("\033[3;5H\033[96mXilianOS\033[0m  /  Xilian-32  /  80 x 30\n\n");
  screen_puts("    Framebuffer: /dev/fb0    160 x 120    RGB332\n\n");
  for (unsigned i = 0; i < 16; ++i) {
    screen_at(4 + (i & 7) * 8, 7 + (i >> 3) * 2);
    static const uint8_t contrast[16] = {15,15,0,0,15,15,0,0,15,0,0,0,0,0,0,0};
    screen_color(contrast[i], i);
    screen_puts("  ");
    screen_putc('0' + i / 10);
    screen_putc('0' + i % 10);
    screen_puts("  ");
  }
  screen_color(7, 0);
  screen_at(4, 12);
  screen_puts("Try: color 14 0    cursor 4 16    fb demo    fb text\n\n");
}

// Only used by the shell, between applications. Borrow the empty ELF staging
// area for one whole-frame write, also efficient on stream-only hardware.
static int draw(int check) {
  static const uint8_t bars[8] = {0xff,0xfc,0x1f,0x1c,0xe3,0xe0,0x03,0x00};
  _Static_assert(FB_SIZE <= ELF_FILE_LIMIT, "Frame fits inactive staging space");
  uint8_t *frame = (uint8_t *)FILE_BASE;
  int fd = fs_open("/dev/fb0", XOS_O_RDWR);
  if (fd < 0) return 0;
  for (unsigned row = 0; row < FB_HEIGHT; ++row) {
    for (unsigned col = 0; col < FB_WIDTH; ++col) {
      unsigned pos = row * FB_WIDTH + col;
      // Both address bytes affect the test value, even across 256-byte boundaries.
      if (check) frame[pos] = (uint8_t)(pos ^ (pos >> 8) ^ 0xa5);
      else frame[pos] = row < 96 ? bars[col / 20] :
        (((col >> 3) ^ (row >> 3)) & 1 ? 0xff : 0);
    }
  }
  int ok = fs_write(fd, frame, FB_SIZE) == FB_SIZE && video_showing();
  if (check) {
    uint8_t pixel;
    for (unsigned pos = 0; ok && pos < FB_SIZE; ++pos)
      ok = video_pixel(pos, &pixel) && pixel == frame[pos];
    uint8_t tail[2] = {0x5a, 0xff};
    if (ok) ok = fs_lseek(fd, -1, 2) == FB_SIZE - 1 && fs_write(fd, tail, 2) == 1 &&
      fs_write(fd, tail, 1) == -28 && video_pixel(FB_SIZE - 1, &pixel) && pixel == 0x5a &&
      video_pixel(0, &pixel) && pixel == frame[0] &&
      fs_lseek(fd, -1, 2) == FB_SIZE - 1 && fs_read(fd, &pixel, 1) == 1 && pixel == 0x5a;
    if (video_graphics(0)) ok = 0;
  }
  fs_close(fd);
  return ok;
}

// Emit only sampled RAM bytes, never the software shadow. ASCII hex keeps
// both frame types clear of the USB protocol's record separator.
static void send_byte(uint8_t value) {
  static const char digits[] = "0123456789ABCDEF";
  tn20_putc(digits[value >> 4]);
  tn20_putc(digits[value & 15]);
}

static void snapshot(int pixels) {
  if (video_type() != VIDEO_DIRECT) {
    con_puts("Readback requires video C2\r\n");
    return;
  }
  uint8_t *buf = (uint8_t *)FILE_BASE;
  unsigned n = 0;
  if (pixels) {
    for (; n < FB_SIZE; ++n) {
      if (!video_pixel(n, buf + n)) {
        con_puts("No complete frame or readback timeout\r\n");
        return;
      }
    }
  } else {
    for (unsigned row = 0; row < ROWS; ++row) {
      for (unsigned col = 0; col < COLS; ++col) {
        if (!video_read_cell(col, row, buf + n, buf + n + 1)) {
          con_puts("Text readback timeout\r\n");
          return;
        }
        n += 2;
      }
    }
  }
  tn20_puts(pixels ? "XOSRAM1 P\r\n" : "XOSRAM1 T\r\n");
  uint32_t sum = 0;
  for (unsigned i = 0; i < n; ++i) {
    sum = sum * 33u + buf[i];
    send_byte(buf[i]);
    if (i % 160 == 159) tn20_puts("\r\n");
  }
  tn20_puts("END ");
  send_byte(sum >> 24);
  send_byte(sum >> 16);
  send_byte(sum >> 8);
  send_byte(sum);
  tn20_puts("\r\n");
}

int screen_command(const char *line) {
  const char *cursor = word(line, "cursor"), *color = word(line, "color");
  const char *screen = word(line, "screen"), *fb = word(line, "fb");
  unsigned a, b;
  if (!cursor && !color && !screen && !fb && !equal(line, "clear")) return 0;
  if (screen && (!*screen || equal(screen, "info"))) {
    if (!video_type()) con_puts("Video unavailable; serial console\r\n");
    else {
      con_puts(video_type() == VIDEO_DIRECT ? "C2 direct 80x30 ANSI16" : "Legacy COM1 mirror");
      con_puts(" | /dev/fb0 160x120 RGB332 19200 bytes | ");
      con_puts(video_showing() ? "graphics\r\n" : "text\r\n");
    }
  } else if (!video_type()) con_puts("Video unavailable\r\n");
  else if ((fb && equal(fb, "dump")) || (screen && equal(screen, "dump"))) snapshot(fb != 0);
  else if (fb) {
    if (equal(fb, "test")) {
      if (video_type() != VIDEO_DIRECT) con_puts("Readback requires video C2\r\n");
      else con_puts(draw(1) ? "FB RAM PASS\r\n" : "FB RAM FAIL\r\n");
    } else if (equal(fb, "demo") || equal(fb, "show")) {
      int ok = equal(fb, "demo") ? draw(0) : !video_graphics(1);
      con_puts(ok ? "Graphics on; use fb text to return\r\n" : "Graphics failed\r\n");
    } else if (equal(fb, "text")) {
      con_puts(!video_graphics(0) ? "Text on\r\n" : "Text failed\r\n");
    } else con_puts("Usage: fb demo|show|text|test|dump\r\n");
  } else if (equal(line, "clear")) {
    video_graphics(0);
    screen_clear();
  } else if (video_type() != VIDEO_DIRECT) con_puts("Direct text requires video C2\r\n");
  else if (cursor) {
    if (!pair(cursor, &a, &b) || !screen_at(a, b)) con_puts("Usage: cursor 0..79 0..29\r\n");
  } else if (color) {
    if (!pair(color, &a, &b) || !screen_color(a, b)) con_puts("Usage: color 0..15 0..15\r\n");
  } else if (equal(screen, "test")) {
    video_graphics(0);
    console_suspend();
    int ok = check_text();
    console_resume();
    screen_clear();
    con_puts(ok ? "TEXT RAM PASS\r\n" : "TEXT RAM FAIL\r\n");
  } else if (equal(screen, "demo")) text_demo();
  else con_puts("Usage: screen info|test|demo|dump\r\n");
  return 1;
}
