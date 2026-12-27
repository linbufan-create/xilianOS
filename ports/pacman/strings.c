// SPDX-License-Identifier: GPL-3.0-only
#include <config.h>
#include <stdlib.h>
#include <string.h>

char *strdup(const char *s) {
  size_t bytes = strlen(s) + 1;
  char *copy = malloc(bytes);
  return copy ? memcpy(copy, s, bytes) : NULL;
}

char *strrchr(const char *s, int c) {
  const char *last = NULL;
  do {
    if (*s == (char)c) last = s;
  } while (*s++);
  return (char *)last;
}
