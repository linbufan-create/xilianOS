// SPDX-License-Identifier: GPL-3.0-only
#pragma once
#include <unistd.h>
typedef unsigned mode_t;
#ifdef XOS_PACMAN
#include <stdint.h>
typedef int pid_t;
typedef unsigned uid_t;
typedef unsigned gid_t;
typedef uint64_t ino_t;
#endif
