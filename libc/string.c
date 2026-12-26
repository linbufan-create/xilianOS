// SPDX-License-Identifier: GPL-3.0-only
#include <string.h>
#include <stdint.h>

size_t strlen(const char *s) {
  size_t i = 0;
  while (s[i]) ++i;
  return i;
}
int strncmp(const char *a, const char *b, size_t n) {
  while (n--) {
    int diff = (unsigned char)*a - (unsigned char)*b;
    if (diff || !*a) return diff;
    ++a;
    ++b;
  }
  return 0;
}
int strcmp(const char *a, const char *b) {
  return strncmp(a, b, SIZE_MAX);
}
char *strcpy(char *dst, const char *src) {
  char *d = dst;
  while ((*d++ = *src++)) {}
  return dst;
}
char *strchr(const char *s, int c) {
  while (*s && *s != (char)c) ++s;
  return *s == (char)c ? (char *)s : NULL;
}
void *memcpy(void *dst, const void *src, size_t n) {
  unsigned char *d = dst;
  const unsigned char *s = src;
  for (size_t i = 0; i < n; ++i) d[i] = s[i];
  return dst;
}
void *memmove(void *dst, const void *src, size_t n) {
  if ((uintptr_t)dst <= (uintptr_t)src) return memcpy(dst, src, n);
  while (n) {
    --n;
    ((unsigned char *)dst)[n] = ((const unsigned char *)src)[n];
  }
  return dst;
}
void *memset(void *dst, int c, size_t n) {
  for (size_t i = 0; i < n; ++i) ((unsigned char *)dst)[i] = (unsigned char)c;
  return dst;
}
int memcmp(const void *a, const void *b, size_t n) {
  for (size_t i = 0; i < n; ++i) {
    int diff = ((const unsigned char *)a)[i] - ((const unsigned char *)b)[i];
    if (diff) return diff;
  }
  return 0;
}
