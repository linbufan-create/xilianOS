// SPDX-License-Identifier: GPL-3.0-only
#ifndef XLC_INTERNAL_H
#define XLC_INTERNAL_H
#include "syscall.h"
#include <stdio.h>
extern const struct xos_api *xlc_api;
struct xlc_file { int fd, eof, error; };
int xlc_output(FILE *, const char *, size_t);
#endif
