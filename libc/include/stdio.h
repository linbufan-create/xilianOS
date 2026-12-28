// SPDX-License-Identifier: GPL-3.0-only
#ifndef XLC_STDIO_H
#define XLC_STDIO_H
#include <unistd.h>
#include <stdarg.h>
#define EOF (-1)
typedef struct xlc_file FILE;
extern FILE *const stdin, *const stdout, *const stderr;
int vfprintf(FILE *, const char *, va_list);
int fflush(FILE *);
#ifdef XLC_LINUX_FS
int rename(const char *oldpath, const char *newpath);
#endif
int printf(const char *format, ...) __attribute__((format(printf,1,2)));
int fprintf(FILE *, const char *format, ...) __attribute__((format(printf,2,3)));
int snprintf(char *, size_t, const char *format, ...) __attribute__((format(printf,3,4)));
int puts(const char *);
int fputs(const char *, FILE *);
int putchar(int);
int getchar(void);
int fgetc(FILE *);
char *fgets(char *, int, FILE *);
FILE *fopen(const char *, const char *);
int fclose(FILE *);
size_t fwrite(const void *, size_t, size_t, FILE *);
size_t fread(void *, size_t, size_t, FILE *);
int fseek(FILE *, long, int);
long ftell(FILE *);
int feof(FILE *);
int ferror(FILE *);
void clearerr(FILE *);
void rewind(FILE *);
#endif
