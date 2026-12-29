// SPDX-License-Identifier: GPL-3.0-only
#pragma once
#include_next <string.h>

// Already linked by xos-cc from ports/pacman/strings.c.
char *strdup(const char *);
char *strndup(const char *, size_t);
char *strrchr(const char *, int);
char *strstr(const char *, const char *);
char *strncpy(char *, const char *, size_t);
int strcoll(const char *, const char *);
char *strsep(char **, const char *);
char *strerror(int);
