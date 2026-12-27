// SPDX-License-Identifier: GPL-3.0-only
#ifndef XOS_VIDEO_H
#define XOS_VIDEO_H
#include <stdint.h>
enum { VIDEO_NONE, VIDEO_MIRROR, VIDEO_DIRECT };
enum { COLS = 80, ROWS = 30, FB_WIDTH = 160, FB_HEIGHT = 120, FB_SIZE = FB_WIDTH * FB_HEIGHT };
int video_init(void);
int video_type(void);
void video_shutdown(void);
int video_graphics(int on);
int video_showing(void);
int video_wide(void);
int video_wide_showing(void);
void video_snapshot(char tag, const uint8_t *buf, unsigned n);
void video_move(unsigned x, unsigned y);
void video_ink(unsigned attr);
void video_cursor(int on);
void video_char(char ch);
void video_clear(void);
void video_scroll(void);
int video_read_cell(unsigned x, unsigned y, uint8_t *ch, uint8_t *attr);
int video_cell(unsigned x, unsigned y, unsigned ch, unsigned attr);
int video_pixel(unsigned pos, uint8_t *pixel);
int fb_read(unsigned pos, void *buf, unsigned count);
int fb_write(unsigned pos, const void *buf, unsigned count);
unsigned fb_query_size(unsigned request);
int fb_query(unsigned request, void *arg);
#endif
