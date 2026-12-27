// SPDX-License-Identifier: GPL-3.0-only
// Keep the optional catalog out of the legacy compressed pROM image.
#include "app.h"

int pkg_shell(char *line) { (void)line; return 0; }
void pkg_help(void) {}
