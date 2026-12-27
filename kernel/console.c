// SPDX-License-Identifier: GPL-3.0-only
// Single foreground terminal. The UART transport and screen share output,
// but only the screen consumes cursor operations and local input echo.
#include "console.h"
#include "video.h"
#include "tn20.h"

static unsigned x, y, ink, shell_ink;
static int bold;
static int overlay;
static void (*capture)(char);
static int wrap;
enum state { PLAIN, ESCAPE, CSI, DISCARD };
static enum state state;
static unsigned param[8], last;
static int private_mode;

void console_overlay(int on) { overlay = on; }
void console_capture(void (*sink)(char)) { capture = sink; }

int screen_at(unsigned col, unsigned row) {
  if (col >= COLS || row >= ROWS || video_type() != VIDEO_DIRECT) return 0;
  x = col;
  y = row;
  wrap = 0;
  video_move(x, y);
  return 1;
}

int screen_color(unsigned fg, unsigned bg) {
  if (fg > 15 || bg > 15 || video_type() != VIDEO_DIRECT) return 0;
  bold = 0;
  ink = fg | (bg << 4);
  video_ink(ink);
  return 1;
}

void screen_clear(void) {
  x = y = wrap = 0;
  state = PLAIN;
  video_clear();
}

void console_init(void) {
  video_init();
  overlay = 0;
  capture = 0;
  x = y = wrap = 0;
  state = PLAIN;
  bold = 0;
  ink = shell_ink = 7;
}

void console_suspend(void) {
  shell_ink = ink;
}

void console_resume(void) {
  // Do not let an unterminated escape, hidden cursor or graphics mode leak
  // into the next shell prompt when an application exits.
  state = PLAIN;
  screen_color(shell_ink & 15, shell_ink >> 4);
  video_cursor(1);
  if (video_showing()) video_graphics(0);
}

static void newline(void) {
  wrap = 0;
  x = 0;
  if (y == ROWS - 1) video_scroll();
  else video_move(0, ++y);
}

// Delay wrapping until the next printable character. A full row followed
// by CR/LF must advance only one line.
static void printable(unsigned char c) {
  if (wrap) newline();
  video_char(c);
  if (x == COLS - 1) wrap = 1;
  else ++x;
}

static void sgr(unsigned p) {
  if (!p) { ink = 7; bold = 0; }
  else if (p == 1) bold = 1;
  else if (p == 22) bold = 0;
  else if (p == 39) ink = (ink & 0xf0) | 7;
  else if (p == 49) ink &= 15;
  else if (p >= 30 && p <= 37) ink = (ink & 0xf0) | (p - 30);
  else if (p >= 90 && p <= 97) ink = (ink & 0xf0) | (p - 90 + 8);
  else if (p >= 40 && p <= 47) ink = (ink & 15) | ((p - 40) << 4);
  else if (p >= 100 && p <= 107) ink = (ink & 15) | ((p - 100 + 8) << 4);
}

static void control(unsigned char c) {
  unsigned n = param[0] ? param[0] : 1;
  if (private_mode) {
    if (!last && n == 25 && (c == 'h' || c == 'l')) video_cursor(c == 'h');
  } else if (c == 'm') {
    for (unsigned i = 0; i <= last; ++i) sgr(param[i]);
    video_ink(bold ? ink | 8 : ink);
  } else if (c == 'H' || c == 'f') {
    unsigned col = last && param[1] ? param[1] : 1;
    screen_at(col > COLS ? COLS - 1 : col - 1, n > ROWS ? ROWS - 1 : n - 1);
  } else if (c == 'J' && param[0] == 2) screen_clear();
  else if (c == 'K' && param[0] <= 2) {
    unsigned first = param[0] ? 0 : x;
    unsigned end = param[0] == 1 ? x + 1 : COLS;
    video_move(first, y);
    for (unsigned i = first; i < end; ++i) video_char(' ');
    screen_at(x, y);
  } else if (c == 'A') screen_at(x, n > y ? 0 : y - n);
  else if (c == 'B') screen_at(x, y + n >= ROWS ? ROWS - 1 : y + n);
  else if (c == 'C') screen_at(x + n >= COLS ? COLS - 1 : x + n, y);
  else if (c == 'D') screen_at(n > x ? 0 : x - n, y);
}

void screen_putc(unsigned char c) {
  if (video_type() != VIDEO_DIRECT) return;
  if (c == 27) { state = ESCAPE; return; }
  if (c == '\n' || c == '\r') {
    state = PLAIN;
    if (c == '\n') newline();
    else screen_at(0, y);
    return;
  }
  if (state == ESCAPE) {
    state = c == '[' ? CSI : PLAIN;
    private_mode = last = param[0] = 0;
    return;
  }
  if (state != PLAIN) {
    if (c >= 0x40 && c <= 0x7e) {
      if (state == CSI) control(c);
      state = PLAIN;
    } else if (state == CSI) {
      if (c == '?' && !last && !param[0]) private_mode = 1;
      else if (c == ';' && last < 7) param[++last] = 0;
      else if (c >= '0' && c <= '9' && param[last] < 1000)
        param[last] = param[last] * 10 + c - '0';
      else state = DISCARD;
    }
    return;
  }
  if (c == '\f') screen_clear();
  else if (c == '\b') {
    if (wrap) wrap = 0;
    else if (x) screen_at(x - 1, y);
  } else if (c == '\t') {
    if (wrap) newline();
    unsigned spaces = 8 - (x & 7);
    while (spaces--) printable(' ');
  } else if (c >= 32 && c < 127) printable(c);
}

void screen_puts(const char *s) { while (*s) screen_putc(*s++); }

void con_putc(char c) {
  tn20_putc(c);
  if (capture) capture(c);
  if (!overlay && c != 30) screen_putc(c);
}
void con_puts(const char *s) { while (*s) con_putc(*s++); }

// This prompt is a serial input request, not part of the program output.
void console_read_prompt(void) {
  void (*sink)(char) = capture;
  capture = 0;
  con_puts("\036read> ");
  capture = sink;
}
