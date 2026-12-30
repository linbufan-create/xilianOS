// SPDX-License-Identifier: GPL-3.0-only
#pragma once
#include_next <stdio.h>
int fseeko(FILE *, off_t, int);
off_t ftello(FILE *);
int fileno(FILE *);
int fputc(int, FILE *);
int putc(int, FILE *);
int getc(FILE *);
void perror(const char *);
int vprintf(const char *, va_list);

// Single conversion only. scanf requires a bounded %Ns. sscanf accepts
// %d, %i, %u, %o, %x or %X. Unsupported formats return EOF with EINVAL.
int scanf(const char *, ...) __attribute__((format(scanf,1,2)));
int sscanf(const char *, const char *, ...) __attribute__((format(scanf,2,3)));

// The small shared formatter only accepts unqualified integer conversions.
int aur_printf(const char *, ...) __attribute__((format(printf,1,2)));
#define printf aur_printf

FILE *freopen(const char *, const char *, FILE *);
int ungetc(int, FILE *);
int aur_fclose(FILE *);
size_t aur_fread(void *, size_t, size_t, FILE *);
int aur_fgetc(FILE *);
int aur_getchar(void);
char *aur_fgets(char *, int, FILE *);
int aur_fseek(FILE *, long, int);
long aur_ftell(FILE *);
void aur_rewind(FILE *);

// Keep the shared stream ABI untouched. Route auto-program reads and
// position changes through the single-byte pushback layer.
#ifndef AUR_STREAM_IMPL
#define fclose aur_fclose
#define fread aur_fread
#define fgetc aur_fgetc
#define getchar aur_getchar
#define fgets aur_fgets
#define fseek aur_fseek
#define ftell aur_ftell
#define rewind aur_rewind
#endif

// Clang bounds array destinations when known. Unknown size retains the
// standard sprintf caller's responsibility to provide adequate space.
#define sprintf(buf, ...) snprintf((buf), __builtin_object_size((buf), 1), __VA_ARGS__)
