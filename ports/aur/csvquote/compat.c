// SPDX-License-Identifier: GPL-3.0-only
// csvquote uses byte delimiters and accepts pipes through stdin.
#include "compat.h"
#include <sys/stat.h>

int optopt;

int getopt(int argc, char *const *argv, const char *spec) {
  static const struct option none[] = {{0}};
  int key = getopt_long(argc, argv, spec, none, NULL);
  // The upstream options that take an operand are -d, -q and -r.
  if (optarg && (!*optarg || optarg[1])) {
    fprintf(stderr, "csvquote: -%c requires a single byte\n", key);
    return '?';
  }
  optopt = key;
  return key;
}

FILE *csv_open(const char *path, const char *mode) {
  struct stat st;
  if (stat(path, &st) || !S_ISREG(st.st_mode)) return NULL;
  return fopen(path, mode);
}
