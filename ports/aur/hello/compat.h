// SPDX-License-Identifier: GPL-3.0-only
// Private GNU Hello 2.12.3 build interface. No global libc or locale changes.
#pragma once
#include <errno.h>
#include <limits.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define PACKAGE_NAME "GNU Hello"
#define PACKAGE_VERSION "2.12.3"
#define ENABLE_NLS 0
#define EXIT_SUCCESS 0
#define EXIT_FAILURE 1
#define _(s) (s)
#define proper_name(s) (s)
#define STRNCMP_LIT(s, lit) strncmp((s), (lit), sizeof(lit) - 1)
#define setlocale(category, name) "C"

extern const char *program_name;
void set_program_name(const char *);
void emit_bug_reporting_address(void);
void emit_try_help(void);
void version_etc(FILE *, const char *, const char *, const char *,
                 const char *, const char *, const char *, const char *, const char *);
void error(int, int, const char *, ...) __attribute__((format(printf,3,4)));
void *xmalloc(size_t);

// The caller uses one hook. Route only this translation unit's exit via it.
int atexit(void (*fn)(void));
void close_stdout(void);
_Noreturn void hello_exit(int);
#define exit hello_exit

// Single-byte C locale. The only wide format in this source is L"%ls\n".
typedef int mbstate_t;
#define mbszero(state) (*(state) = 0)
size_t mbsrtowcs(wchar_t *, const char **, size_t, mbstate_t *);
int wprintf(const wchar_t *, const wchar_t *);
