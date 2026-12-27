// SPDX-License-Identifier: GPL-3.0-only
// The legacy embedded build keeps its complete kernel inside the C2 pROM.
#include "ui.h"

void ui_boot(char *note) { (void)note; }
void ui_help(void) {}
int ui_active(void) { return 0; }
int ui_command(const char *line, char *note) {
  (void)line;
  (void)note;
  return 0;
}
