// SPDX-License-Identifier: GPL-3.0-only
#pragma once
#include_next <getopt.h>
extern int optopt, opterr;
int getopt(int, char *const *, const char *);
