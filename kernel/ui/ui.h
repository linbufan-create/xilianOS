// SPDX-License-Identifier: GPL-3.0-only
// Foreground UI. The UART line protocol remains available on every screen.
#ifndef XOS_UI_H
#define XOS_UI_H
#include "../vfs.h"
enum ui_page { HOME, VOLUMES, BROWSE, PREVIEW, NOTES, SYSTEM };
enum { UI_ENTRIES = 64, UI_ROWS = 6, UI_WIDTH = 23, UI_LINES = 7, UI_NOTE = 64 };

struct desktop {
  enum ui_page page;
  unsigned home, volume, index, count, scroll, lines;
  char path[272];
  struct xos_dirent files[UI_ENTRIES];
  unsigned sizes[UI_ENTRIES];
  const char *message;
  char *note;
  char content[UI_LINES][UI_WIDTH + 1];
  char used[11];
};

void ui_help(void);
int ui_active(void);
int ui_command(const char *line, char *note);
void ui_number(char *out, unsigned value);
void ui_tui(const struct desktop *d);
extern const char *const ui_apps[4], *const ui_volumes[3];
#endif
