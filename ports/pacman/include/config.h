// SPDX-License-Identifier: GPL-3.0-only
// Extra declarations used by the unmodified freestanding vercmp build.
#pragma once
#define EXIT_SUCCESS 0
#define EXIT_FAILURE 1
#ifdef XOS_PACMAN
#include <stddef.h>
#define PACKAGE_VERSION "3.5.4"
#define LIB_VERSION "6.0.4"
#define PATH_MAX 512
#define ROOTDIR "/ram/"
#define DBPATH "/ram/db/"
#define CONFFILE "/ram/pm.conf"
#define LOGFILE "/ram/pm.log"
#define CACHEDIR "/ram/cache/"
#define HAVE_STRUCT_DIRENT_D_TYPE 1
#define HAVE_STRNDUP 1
char *strstr(const char *, const char *);
char *strndup(const char *, size_t);
char *strncpy(char *, const char *, size_t);
int strcoll(const char *, const char *);
char *strerror(int);
char *strsep(char **, const char *);
#endif
char *strdup(const char *);
char *strrchr(const char *, int);
