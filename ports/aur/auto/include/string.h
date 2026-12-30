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
size_t strspn(const char *, const char *);
size_t strcspn(const char *, const char *);
char *strpbrk(const char *, const char *);
char *strtok(char *, const char *);
char *strtok_r(char *, const char *, char **);
char *strcat(char *, const char *);
char *strncat(char *, const char *, size_t);
size_t strnlen(const char *, size_t);
void *memchr(const void *, int, size_t);
