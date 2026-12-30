// SPDX-License-Identifier: GPL-3.0-only
#pragma once
#include <stdint.h>
intmax_t strtoimax(const char *, char **, int);
uintmax_t strtoumax(const char *, char **, int);
#define PRId32 "d"
#define PRIu32 "u"
#define PRIx32 "x"
#define PRId64 "lld"
#define PRIu64 "llu"
#define PRIx64 "llx"
#define PRIdMAX "jd"
#define PRIuMAX "ju"
#define PRIxMAX "jx"
