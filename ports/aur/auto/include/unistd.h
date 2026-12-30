// SPDX-License-Identifier: GPL-3.0-only
#pragma once
#include_next <unistd.h>
#include <getopt.h>
extern char **environ;
int isatty(int);
