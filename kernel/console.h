// SPDX-License-Identifier: GPL-3.0-only
#ifndef XOS_CONSOLE_H
#define XOS_CONSOLE_H
void console_init(void);
void console_overlay(int on);
// Optional observer of the foreground console stream. NULL detaches it.
void console_capture(void (*sink)(char));
void console_read_prompt(void);
void console_suspend(void);
void console_resume(void);
void con_putc(char c);
void con_puts(const char *s);
// Screen-only path. No UART writes, including for control sequences.
void screen_putc(unsigned char c);
void screen_puts(const char *s);
void screen_clear(void);
int screen_at(unsigned x, unsigned y);
int screen_color(unsigned fg, unsigned bg);
int screen_command(const char *line);
#endif
