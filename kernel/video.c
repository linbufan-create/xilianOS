// SPDX-License-Identifier: GPL-3.0-only
// Xilian-32 portable video ports. No physical address or DMA is exposed.
#include "video.h"
#include "../apps/fb.h"
#include "tn20.h"
#include <string.h>

enum {
  MODE = 0x3d0, PIXEL, GLYPH, COLUMN, ROW, ATTR, LOW, HIGH,
  FLAGS, SAMPLE_CHAR, SAMPLE_ATTR, SAMPLE_PIXEL
};
enum { TEXT, GRAPHICS, REWIND, CLEAR, DIRECT, MIRROR, HIDE, SHOW, SCROLL };
enum { FULL = 2, BUSY = 4, SAMPLED = 8 };
static int type, initialized;
static uint8_t pixels[FB_SIZE];

// Failure must never keep the UART shell from starting or returning to ROM.
static int wait_flags(unsigned mask, unsigned expected) {
  for (unsigned i = 0; i < 4096; ++i)
    if ((tn20_in(FLAGS) & mask) == expected) return 1;
  return 0;
}

static void fill(unsigned command) {
  tn20_out(MODE, command);
  if (!wait_flags(BUSY | 1, 1)) {
    tn20_out(MODE, MIRROR);
    type = VIDEO_MIRROR;
  }
}

int video_init(void) {
  type = VIDEO_NONE;
  initialized = 0;
#ifdef XOS_PC
  return type; // COM1 only. Do not probe VGA ports as Xilian video hardware.
#endif
  if ((tn20_in(MODE) & 0xfc) != 0xb0) return type;
  type = VIDEO_MIRROR;
  tn20_out(MODE, TEXT);
  // A warm driver probe must not expose pixels owned by the previous session.
  memset(pixels, 0, sizeof pixels);
  if (tn20_in(GLYPH) == 0xc2) {
    type = VIDEO_DIRECT;
    fill(DIRECT);
  }
  return type;
}

int video_type(void) { return type; }
int video_wide(void) {
  return type == VIDEO_DIRECT && (tn20_in(0x3dc) & 0xfb) == 0xd2 &&
         (tn20_in(0x3dd) & 0xfc) == 0xe0;
}
int video_wide_showing(void) { return video_wide() && (tn20_in(0x3dd) & 1); }
int video_showing(void) { return type && ((tn20_in(MODE) & 1) || video_wide_showing()); }
void video_shutdown(void) {
  if (type) tn20_out(MODE, type == VIDEO_DIRECT ? MIRROR : TEXT);
  type = VIDEO_NONE;
}

void video_move(unsigned x, unsigned y) {
  if (type != VIDEO_DIRECT || x >= COLS || y >= ROWS) return;
  tn20_out(COLUMN, x);
  tn20_out(ROW, y);
}
void video_ink(unsigned attr) {
  if (type == VIDEO_DIRECT) tn20_out(ATTR, attr);
}
void video_char(char ch) {
  if (type == VIDEO_DIRECT) tn20_out(GLYPH, ch);
}
void video_cursor(int on) {
  if (type == VIDEO_DIRECT) tn20_out(MODE, on ? SHOW : HIDE);
}
void video_clear(void) {
  if (type == VIDEO_DIRECT) fill(CLEAR);
  else if (type) tn20_out(MODE, CLEAR);
}
void video_scroll(void) {
  if (type == VIDEO_DIRECT) fill(SCROLL);
}

// Read video RAM itself, preserving the terminal location.
int video_read_cell(unsigned x, unsigned y, uint8_t *ch, uint8_t *attr) {
  if (type != VIDEO_DIRECT || x >= COLS || y >= ROWS) return 0;
  unsigned cx = tn20_in(COLUMN), cy = tn20_in(ROW);
  video_move(x, y);
  int ok = wait_flags(SAMPLED, SAMPLED);
  if (ok) {
    *ch = tn20_in(SAMPLE_CHAR);
    *attr = tn20_in(SAMPLE_ATTR);
  }
  video_move(cx, cy);
  return ok;
}

int video_cell(unsigned x, unsigned y, unsigned ch, unsigned attr) {
  uint8_t c, a;
  return video_read_cell(x, y, &c, &a) && c == ch && a == attr;
}

static void seek_pixel(unsigned pos) {
  tn20_out(LOW, pos);
  tn20_out(HIGH, pos >> 8);
}
int video_pixel(unsigned pos, uint8_t *pixel) {
  if (type != VIDEO_DIRECT || !initialized || pos >= FB_SIZE) return 0;
  seek_pixel(pos);
  if (!wait_flags(SAMPLED, SAMPLED)) return 0;
  *pixel = tn20_in(SAMPLE_PIXEL);
  return 1;
}

// The shadow is authoritative for file reads, including legacy write-only
// hardware. Initialize the entire frame before exposing the first update.
static int flush(unsigned pos, unsigned n) {
  if (!initialized || type == VIDEO_MIRROR) {
    tn20_out(MODE, REWIND);
    pos = 0;
    n = FB_SIZE;
  } else seek_pixel(pos);
  const uint8_t *p = pixels + pos;
  while (n--) tn20_out(PIXEL, *p++);
  initialized = (tn20_in(MODE) & FULL) != 0;
  return initialized ? 0 : -5;
}

int video_graphics(int on) {
  if (!type) return -19;
  if (on && !initialized && flush(0, FB_SIZE)) return -5;
  tn20_out(MODE, on ? GRAPHICS : TEXT);
  return video_showing() == !!on ? 0 : -5;
}

int fb_read(unsigned pos, void *buf, unsigned count) {
  if (!type) return -19;
  if (pos >= FB_SIZE) return 0;
  if (count > FB_SIZE - pos) count = FB_SIZE - pos;
  memcpy(buf, pixels + pos, count);
  return (int)count;
}

int fb_write(unsigned pos, const void *buf, unsigned count) {
  if (!type) return -19;
  if (!count) return 0;
  if (pos >= FB_SIZE) return -28;
  if (count > FB_SIZE - pos) count = FB_SIZE - pos;
  memcpy(pixels + pos, buf, count);
  if (flush(pos, count) || video_graphics(1)) return -5;
  return (int)count;
}

unsigned fb_query_size(unsigned request) {
  if (request == FBIOGET_VSCREENINFO) return sizeof(struct fb_var_screeninfo);
  if (request == FBIOGET_FSCREENINFO) return sizeof(struct fb_fix_screeninfo);
  return 0;
}

int fb_query(unsigned request, void *arg) {
  // Static zero initialization also clears the padding in the wire records.
  static const struct fb_var_screeninfo var = {
    .xres = FB_WIDTH, .xres_virtual = FB_WIDTH,
    .yres = FB_HEIGHT, .yres_virtual = FB_HEIGHT,
    .bits_per_pixel = 8, .width = UINT32_MAX, .height = UINT32_MAX,
    .red = {5, 3, 0}, .green = {2, 3, 0}, .blue = {0, 2, 0}
  };
  static const struct fb_fix_screeninfo fix = {
    .id = "Xilian32", .smem_len = FB_SIZE, .line_length = FB_WIDTH,
    .type = FB_TYPE_PACKED_PIXELS, .visual = FB_VISUAL_TRUECOLOR
  };
  if (request == FBIOGET_VSCREENINFO) memcpy(arg, &var, sizeof var);
  else if (request == FBIOGET_FSCREENINFO) memcpy(arg, &fix, sizeof fix);
  else return -25;
  return 0;
}

static void send_byte(uint8_t value) {
  static const char digits[] = "0123456789ABCDEF";
  tn20_putc(digits[value >> 4]);
  tn20_putc(digits[value & 15]);
}

// T and P contain hardware samples. W carries the packed desktop shadow.
static void serial_string(const char *s) {
  while (*s) tn20_putc(*s++);
}

void video_snapshot(char tag, const uint8_t *buf, unsigned n) {
  serial_string("XOSRAM1 ");
  tn20_putc(tag);
  serial_string("\r\n");
  uint32_t sum = 0;
  for (unsigned i = 0; i < n; ++i) {
    sum = sum * 33u + buf[i];
    send_byte(buf[i]);
    if (i % 160 == 159) serial_string("\r\n");
  }
  serial_string("END ");
  send_byte(sum >> 24);
  send_byte(sum >> 16);
  send_byte(sum >> 8);
  send_byte(sum);
  serial_string("\r\n");
}
