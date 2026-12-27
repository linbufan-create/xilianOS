// SPDX-License-Identifier: GPL-3.0-only
// Fixed-width Linux i386 fbdev query ABI. This driver has one fixed RGB332 mode.
#ifndef XOS_FB_H
#define XOS_FB_H
#include <stdint.h>
#define FBIOGET_VSCREENINFO 0x4600u
#define FBIOGET_FSCREENINFO 0x4602u
#define FB_TYPE_PACKED_PIXELS 0u
#define FB_VISUAL_TRUECOLOR 2u
struct fb_bitfield { uint32_t offset, length, msb_right; };
struct fb_var_screeninfo {
  uint32_t xres, yres, xres_virtual, yres_virtual, xoffset, yoffset;
  uint32_t bits_per_pixel, grayscale;
  struct fb_bitfield red, green, blue, transp;
  uint32_t nonstd, activate, height, width, accel_flags, pixclock;
  uint32_t left_margin, right_margin, upper_margin, lower_margin;
  uint32_t hsync_len, vsync_len, sync, vmode, rotate, colorspace, reserved[4];
};
struct fb_fix_screeninfo {
  char id[16];
  uint32_t smem_start, smem_len, type, type_aux, visual;
  uint16_t xpanstep, ypanstep, ywrapstep;
  uint32_t line_length, mmio_start, mmio_len, accel;
  uint16_t capabilities, reserved[2];
};
_Static_assert(sizeof(struct fb_var_screeninfo) == 160, "fb_var_screeninfo i386");
_Static_assert(sizeof(struct fb_fix_screeninfo) == 68, "fb_fix_screeninfo i386");
#endif
