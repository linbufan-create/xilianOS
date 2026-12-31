// SPDX-License-Identifier: GPL-3.0-only
// The shell may borrow the idle app arena for one create-only environment.
#ifndef XOS_XENV_H
#define XOS_XENV_H
#include <stdint.h>
#define XENV_LIMIT 0xa2000u
int xenv_encode(uint8_t *data);
int xenv_decode(const uint8_t *data, unsigned size);
void xenv_command(const char *args);
#endif
