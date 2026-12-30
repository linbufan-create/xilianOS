// SPDX-License-Identifier: GPL-3.0-only
#pragma once
#include_next <unistd.h>
#include <getopt.h>
extern char **environ;
int isatty(int);
int dup(int);
int dup2(int, int);
int dup3(int, int, int);
ssize_t pread(int, void *, size_t, off_t);
ssize_t pwrite(int, const void *, size_t, off_t);
int getpagesize(void);
