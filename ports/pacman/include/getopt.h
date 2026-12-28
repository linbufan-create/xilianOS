// SPDX-License-Identifier: GPL-3.0-only
#pragma once
struct option {
  const char *name;
  int has_arg;
  int *flag;
  int val;
};
enum { no_argument, required_argument, optional_argument };
extern int optind;
extern char *optarg;
int getopt_long(int, char *const *, const char *, const struct option *, int *);
