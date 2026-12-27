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

#ifdef XOS_PACMAN
#include <errno.h>

char *strstr(const char *s, const char *needle) {
  size_t n = strlen(needle);
  if (!n) return (char *)s;
  for (; *s; ++s)
    if (*s == *needle && !strncmp(s, needle, n)) return (char *)s;
  return NULL;
}

char *strndup(const char *s, size_t n) {
  size_t len = 0;
  while (len < n && s[len]) ++len;
  char *copy = malloc(len + 1);
  if (copy) {
    memcpy(copy, s, len);
    copy[len] = 0;
  }
  return copy;
}

char *strncpy(char *dst, const char *src, size_t n) {
  size_t i = 0;
  while (i < n && src[i]) {
    dst[i] = src[i];
    ++i;
  }
  memset(dst + i, 0, n - i);
  return dst;
}

int strcoll(const char *a, const char *b) { return strcmp(a, b); }

char *strsep(char **cursor, const char *delimiters) {
  char *start = *cursor;
  if (!start) return NULL;
  char *end = start;
  while (*end && !strchr(delimiters, *end)) ++end;
  if (*end) {
    *end = 0;
    *cursor = end + 1;
  } else *cursor = NULL;
  return start;
}

char *strerror(int error) {
  switch (error) {
    case ENOENT: return "No such file or directory";
    case ENOMEM: return "Out of memory";
    case EACCES: return "Permission denied";
    case EIO: return "I/O error";
    case EMFILE: return "Too many open files";
    case ENOTDIR: return "Not a directory";
    case EISDIR: return "Is a directory";
    case ENAMETOOLONG: return "File name too long";
    case ENOSPC: return "No space left on device";
    case EEXIST: return "File exists";
    case EROFS: return "Read-only file system";
    case EBUSY: return "Device or resource busy";
    case EINVAL: return "Invalid argument";
    default: return "Unknown error";
  }
}
#endif
