// SPDX-License-Identifier: GPL-3.0-only
#pragma once
#include "../../../libc/include/fcntl.h"
#ifdef XOS_PACMAN
#define O_LARGEFILE 0x8000
#define O_CLOEXEC 0x80000
#endif
