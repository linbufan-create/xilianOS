// SPDX-License-Identifier: GPL-3.0-only
#pragma once
#include "../../../libc/include/unistd.h"
#ifdef XOS_PACMAN
#define F_OK 0
#define X_OK 1
#define W_OK 2
#define R_OK 4
int access(const char *, int);
char *realpath(const char *, char *);
#endif
