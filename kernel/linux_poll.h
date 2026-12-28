// SPDX-License-Identifier: GPL-3.0-only
#ifndef XOS_LINUX_POLL_H
#define XOS_LINUX_POLL_H
#include <stdint.h>

// Linux i386 event bits. Only the reporting side sets ERR, HUP and NVAL.
enum {
  LP_IN = 1, LP_OUT = 4, LP_ERR = 8, LP_HUP = 16, LP_NVAL = 32,
  LP_RDNORM = 64, LP_WRNORM = 256,
  LP_READ = LP_IN | LP_RDNORM, LP_WRITE = LP_OUT | LP_WRNORM
};

unsigned linux_pipe_events(void);
int linux_is_mux(unsigned nr);
int linux_mux_ready(unsigned watch, int buffered);
int linux_mux(unsigned nr, uint32_t a, uint32_t b, uint32_t c, uint32_t d,
              uint32_t e, uint32_t f, uint32_t heap, int buffered, unsigned *watch);
#endif
