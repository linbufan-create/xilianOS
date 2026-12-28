// SPDX-License-Identifier: GPL-3.0-only
// Foreground UI. The UART line protocol remains available on every screen.
#ifndef XOS_UI_H
#define XOS_UI_H
#include "../vfs.h"
enum ui_page { HOME, VOLUMES, BROWSE, PREVIEW, NOTES, SYSTEM, CHOOSE };
enum { UI_TASKS = 3 };  // Files, Notes and System. Shell ends the session.
enum { UI_ENTRIES = 64, UI_ROWS = 6, UI_MAX_ROWS = 8, UI_WIDTH = 23, UI_LINES = 7,
       UI_NOTE = 64 };
// The 209x110 window has a three-pixel shadow between the top bar and dock.
enum { UI_WIN_X = 21, UI_WIN_Y = 24, UI_MAX_X = 320-212, UI_MIN_Y = 14, UI_MAX_Y = 146-113 };
enum ui_side { FLOATING, SNAP_LEFT, SNAP_RIGHT };
struct ui_origin { unsigned x, y, maximized; enum ui_side side; };

// Display the complete program basename, including on the confirmation card.
enum { UI_APP_ROWS = 4, UI_APP_NAME = 22, UI_APP_LIMIT = UI_TASKS + UI_ENTRIES,
       UI_PIN_LIMIT = 8, UI_RECENT_LIMIT = 8, UI_APP_ARGS = 30 };
enum ui_picker { APPS_CLOSED, APPS_LIST, APPS_CONFIRM, APPS_OUTPUT, APPS_FORGET };
enum ui_catalog { APPS_ALL, APPS_PINNED, APPS_RECENT };
enum { UI_OUT_WIDTH = 42, UI_OUT_ROWS = 7, UI_OUT_LINES = UI_OUT_ROWS * 6 };
struct ui_output {
  char name[UI_APP_NAME+1];
  char lines[UI_OUT_LINES][UI_OUT_WIDTH+1];
  unsigned first, count, column, page, pages, clipped;
};
struct ui_result {
  uint8_t app;  // Built-in index or UI_TASKS for an executable in /ram/bin.
  char name[UI_APP_NAME+1];
  uint8_t match_at;  // First matching character when the filter is nonempty.
  uint8_t pinned;
};
struct ui_launcher {
  enum ui_picker mode;
  unsigned index, count;
  char query[UI_APP_NAME+1];
  char args[UI_APP_ARGS+1];  // One review only. Never part of an app's identity.
  uint8_t invalid_args;
  struct ui_result items[UI_APP_LIMIT];
  unsigned pin_count, pins_ordered;
  struct ui_result pins[UI_PIN_LIMIT];  // Session only. Lookup uses app and exact name.
  unsigned recent_count;
  struct ui_result recent[UI_RECENT_LIMIT];  // Most recently opened first.
  enum ui_catalog catalog;
  struct ui_result return_to;  // Selected item temporarily hidden by a list filter.
};

struct desktop {
  enum ui_page page;
  // HOME means no suspended file view. Files already owns the listing and bytes.
  enum ui_page resume;
  unsigned resume_scroll;
  const char *resume_message;
  unsigned choice, graphical, hidden;
  unsigned switching, focus, previous;  // previous == UI_TASKS until a direct switch.
  unsigned home, volume, index, count, scroll, lines, cropped;
  struct ui_origin windows[UI_TASKS];
  struct ui_launcher apps;
  struct ui_output output;
  char path[272];
  struct xos_dirent files[UI_ENTRIES];
  unsigned sizes[UI_ENTRIES];
  const char *message;
  char *note;
  // Both documents can be visible in a split view. Other renderers read content.
  char (*content)[UI_WIDTH + 1];
  char documents[2][UI_LINES][UI_WIDTH + 1];  // Files and Notes.
  char adjacent[UI_LINES][UI_WIDTH + 1];  // Other page in a maximized preview.
  char used[11];
};

void ui_boot(char *note);
void ui_help(void);
int ui_active(void);
unsigned ui_companion(const struct desktop *d);
int ui_command(const char *line, char *note);
void ui_number(char *out, unsigned value);
int ui_gui(const struct desktop *d);
int ui_wide(const struct desktop *d);
int ui_wide_move(const struct desktop *d, unsigned old);
void ui_wide_dump(void);
int ui_gui_move(const struct desktop *d, unsigned old);
void ui_tui(const struct desktop *d);
extern const char *const ui_apps[4], *const ui_volumes[3];
#endif
