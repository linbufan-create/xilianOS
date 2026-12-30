// SPDX-License-Identifier: GPL-3.0-only
#pragma once
#include <time.h>

typedef long suseconds_t;
struct timeval { time_t tv_sec; suseconds_t tv_usec; };
int gettimeofday(struct timeval *, void *);
