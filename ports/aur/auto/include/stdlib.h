// SPDX-License-Identifier: GPL-3.0-only
#pragma once
#include_next <stdlib.h>
int atoi(const char *);
long atol(const char *);
long strtol(const char *, char **, int);
unsigned long strtoul(const char *, char **, int);
char *getenv(const char *);
void srandom(unsigned);
long random(void);
