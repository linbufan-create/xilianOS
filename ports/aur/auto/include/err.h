// SPDX-License-Identifier: GPL-3.0-only
#pragma once
_Noreturn void errx(int, const char *, ...);
_Noreturn void err(int, const char *, ...);
void warnx(const char *, ...);
void warn(const char *, ...);
