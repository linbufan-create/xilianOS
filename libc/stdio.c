// SPDX-License-Identifier: GPL-3.0-only
#include "internal.h"
#include <errno.h>
#include <stdlib.h>
#include <string.h>

static FILE streams[3] = {{.fd = 0}, {.fd = 1}, {.fd = 2}};
FILE *const stdin = &streams[0];
FILE *const stdout = &streams[1];
FILE *const stderr = &streams[2];

FILE *fopen(const char *path, const char *mode) {
  char kind = *mode;
  if (!kind || !strchr("rwa", kind)) {
    errno = EINVAL;
    return NULL;
  }
  ++mode;
  int binary = *mode == 'b';
  if (binary) ++mode;
  int update = *mode == '+';
  if (update) ++mode;
  if (!binary && *mode == 'b') ++mode;
  if (*mode) {
    errno = EINVAL;
    return NULL;
  }
  unsigned flags = update ? XOS_O_RDWR : kind == 'r' ? 0 : XOS_O_WRONLY;
  if (kind == 'w') flags |= XOS_O_CREAT | XOS_O_TRUNC;
  if (kind == 'a') flags |= XOS_O_CREAT | XOS_O_APPEND;
  // Reserve the stream before a potentially destructive O_TRUNC.
  FILE *f = calloc(1, sizeof *f);
  if (!f) return NULL;
  int fd = xos_open(xlc_api, path, flags);
  if (fd < 0) {
    free(f);
    errno = -fd;
    return NULL;
  }
  f->fd = fd;
  if (kind == 'a' && !update) lseek(fd, 0, SEEK_END);
  return f;
}
int fclose(FILE *f) {
  int rc = close(f->fd);
  if (f != stdin && f != stdout && f != stderr) free(f);
  return rc;
}
size_t fread(void *buf, size_t size, size_t count, FILE *f) {
  if (!count || !size || f->eof) return 0;
  if (size > SIZE_MAX / count) {
    errno = EOVERFLOW;
    f->error = 1;
    return 0;
  }
  size_t bytes = size * count;
  size_t n = 0;
  while (n < bytes) {
    int got = read(f->fd, (char *)buf + n, bytes - n);
    if (got <= 0) {
      if (got < 0) f->error = 1;
      else f->eof = 1;
      break;
    }
    n += (size_t)got;
  }
  return n / size;
}
size_t fwrite(const void *buf, size_t size, size_t count, FILE *f) {
  if (!size || !count) return 0;
  if (size > INT32_MAX / count) {
    errno = EOVERFLOW;
    f->error = 1;
    return 0;
  }
  int written = write(f->fd, buf, size * count);
  if (written < 0 || (size_t)written != size * count) f->error = 1;
  return written < 0 ? 0 : (size_t)written / size;
}
int fgetc(FILE *f) {
  unsigned char c;
  return fread(&c, 1, 1, f) == 1 ? c : EOF;
}
int getchar(void) {
  return fgetc(stdin);
}
char *fgets(char *buf, int n, FILE *f) {
  if (n < 1) return NULL;
  int i = 0;
  while (i < n - 1) {
    int c = fgetc(f);
    if (c == EOF) {
      if (!i || ferror(f)) return NULL;
      break;
    }
    buf[i++] = (char)c;
    if (c == '\n') break;
  }
  buf[i] = 0;
  return buf;
}
int fseek(FILE *f, long offset, int whence) {
  if (lseek(f->fd, offset, whence) < 0) return -1;
  f->eof = 0;
  return 0;
}
long ftell(FILE *f) {
  return lseek(f->fd, 0, SEEK_CUR);
}
void clearerr(FILE *f) {
  f->eof = f->error = 0;
}
void rewind(FILE *f) {
  fseek(f, 0, SEEK_SET);
  clearerr(f);
}
// Every stream writes synchronously. No buffered output remains to flush.
int fflush(FILE *f) { return f && f->error ? EOF : 0; }
int feof(FILE *f) { return f->eof; }
int ferror(FILE *f) { return f->error; }

int xlc_output(FILE *f, const char *buf, size_t n) {
  return fwrite(buf, 1, n, f) == n ? 0 : EOF;
}
int putchar(int c) {
  unsigned char byte = (unsigned char)c;
  return xlc_output(stdout, (const char *)&byte, 1) == EOF ? EOF : byte;
}
int fputs(const char *s, FILE *f) {
  return xlc_output(f, s, strlen(s));
}
int puts(const char *s) {
  return fputs(s, stdout) == EOF || putchar('\n') == EOF ? EOF : 0;
}
