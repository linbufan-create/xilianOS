// SPDX-License-Identifier: GPL-3.0-only
// One selection model. Keep no file descriptors live across commands.
#include "ui.h"
#include "pixels.h"
#include "../app.h"
#include "../console.h"
#include "../video.h"
#include <string.h>

const char *const ui_apps[] = {"Files", "Notes", "System", "Shell"};
const char *const ui_volumes[] = {"/ram", "/sd", "/dev"};
static struct desktop d;
static int active;
static unsigned char preview[1024];
static unsigned length;

static int same(const char *a, const char *b) {
  while (*a && *a == *b) { ++a; ++b; }
  return *a == *b;
}

void ui_number(char *out, unsigned value) {
  char buf[10];
  unsigned n = 0;
  do {
    buf[n++] = '0' + value % 10;
    value /= 10;
  } while (value);
  while (n) *out++ = buf[--n];
  *out = 0;
}

// Never interpret file contents as cursor controls or UART prompts.
static void wrap(const unsigned char *p, unsigned n) {
  unsigned row = 0, col = 0;
  // Pair pages 1-2, 3-4, etc. The normal GUI and TUI still use the active page.
  unsigned other = ((d.scroll / UI_LINES) ^ 1u) * UI_LINES;
  d.content = d.documents[d.page == NOTES];
  memset(d.content, 0, sizeof d.documents[0]);
  memset(d.adjacent, 0, sizeof d.adjacent);
  for (unsigned i = 0; i < n; ++i) {
    unsigned ch = p[i];
    if (ch == '\r' || ch == '\n') {
      if (ch == '\r' && i + 1 < n && p[i+1] == '\n') ++i;
      ++row;
      col = 0;
    } else {
      if (col == UI_WIDTH) { ++row; col = 0; }
      char safe = ch >= 32 && ch < 127 ? ch : '.';
      if (row >= d.scroll && row - d.scroll < UI_LINES) d.content[row - d.scroll][col] = safe;
      if (row >= other && row - other < UI_LINES) d.adjacent[row - other][col] = safe;
      ++col;
    }
  }
  d.lines = row + (col != 0);
}

static void refresh(unsigned select) {
  d.page = BROWSE;
  d.index = d.count = d.cropped = 0;
  d.message = 0;
  int fd = fs_open(d.path, XOS_O_DIRECTORY);
  if (fd < 0) { d.message = "Cannot open folder"; return; }
  fs_file(fd)->budget = 257;
  struct listing meta;
  // Fill each entry in place. A struct assignment emits unsupported REP MOVSB.
  int rc = 0;
  while (d.count < UI_ENTRIES && (rc = fs_next(fd, &d.files[d.count], &meta)) > 0)
    d.sizes[d.count++] = meta.size;
  if (d.count == UI_ENTRIES) {
    struct xos_dirent more;
    rc = fs_getdents(fd, &more);
    if (rc > 0) { d.cropped = 1; d.message = "First 64 entries"; }
  }
  if (fs_close(fd) || rc < 0) {
    d.message = "Directory read failed";
    d.count = 0;
  } else if (!d.count) d.message = "Empty folder";
  if (select < d.count) d.index = select;
}

static void view(void) {
  if (!d.count) return;
  const struct xos_dirent *item = d.files + d.index;
  if (item->type == XOS_DT_CHR) { d.message = "Device info only"; return; }
  unsigned end = 0;
  while (d.path[end]) ++end;
  unsigned n = 0;
  const char *name = item->name;
  while (name[n]) {
    if (name[n] == '/' || name[n] == '\\' || name[n] == ':') {
      d.message = "Invalid name";
      return;
    }
    ++n;
  }
  if (!n || same(name, ".") || same(name, "..")) { d.message = "Invalid name"; return; }
  if (end + n + 2 > sizeof d.path) { d.message = "Path too long"; return; }
  d.path[end] = '/';
  memcpy(d.path + end + 1, name, n + 1);
  if (item->type == XOS_DT_DIR) { refresh(0); return; }
  int fd = fs_open(d.path, 0);
  d.path[end] = 0;
  if (fd < 0) { d.message = "Cannot open file"; return; }
  // A foreground ELF can resize a file while its directory stays cached.
  // Snapshot the size from the same handle as the newly opened preview.
  struct file *opened = fs_file(fd);
  opened->budget = 257;
  unsigned total = opened->ops->size(opened);
  int got = fs_read(fd, preview, sizeof preview);
  if (fs_close(fd) || got < 0) { d.message = "File read failed"; return; }
  length = (unsigned)got;
  d.sizes[d.index] = total;  // Maximized preview details use this value.
  d.page = PREVIEW;
  d.message = !length ? "Empty file" : total > length ? "Preview truncated" : 0;
  d.scroll = 0;
  wrap(preview, length);
}

static void folder(void) {
  const char *p = ui_volumes[d.volume];
  unsigned i = 0;
  while (p[i]) { d.path[i] = p[i]; ++i; }
  d.path[i] = 0;
  refresh(0);
}

static void workspace(void) {
  d.page = d.resume = HOME;
  d.switching = d.hidden = 0;
  d.previous = UI_TASKS;
  d.message = 0;
}

static void back(void) {
  d.message = 0;
  if (d.page == PREVIEW) refresh(d.index);
  else if (d.page == BROWSE) {
    unsigned i = 0;
    while (d.path[i]) ++i;
    while (i && d.path[i - 1] != '/') --i;
    if (i <= 1) d.page = VOLUMES;
    else { d.path[i-1] = 0; refresh(0); }
  } else workspace();
}

static unsigned cycle(unsigned at, unsigned count, int forward) {
  if (!count) return 0;
  if (forward) return at + 1 < count ? at + 1 : 0;
  return at ? at - 1 : count - 1;
}

static void move(int forward) {
  if (d.page == CHOOSE) d.choice = cycle(d.choice, 3, forward);
  if (d.page == HOME) d.home = cycle(d.home, 4, forward);
  if (d.page == VOLUMES) d.volume = cycle(d.volume, 3, forward);
  if (d.page == BROWSE && d.count) {
    d.index = cycle(d.index, d.count, forward);
    d.message = d.cropped ? "First 64 entries" : 0;
  }
  if (d.page == PREVIEW) {
    if (forward && d.scroll + UI_LINES < d.lines) d.scroll += UI_LINES;
    if (!forward && d.scroll) d.scroll -= UI_LINES;
    wrap(preview, length);
  }
}

static void leave(void) {
  if (!active) return;
  d.apps.mode = APPS_CLOSED;
  d.apps.args[0] = d.apps.invalid_args = 0;
  d.switching = 0;
  active = 0;
  px_release();
  console_overlay(0);
  console_resume();
  screen_clear();
}

static void notes(void) {
  unsigned n = 0;
  while (d.note[n]) ++n;
  d.scroll = 0;
  d.page = NOTES;
  d.message = n ? 0 : "No note yet";
  wrap((const unsigned char *)d.note, n);
}

// The file list and preview bytes are private to Files. Restore the scroll
// position and adjacent page from the cached bytes on return from Notes.
// Direct task switches never reopen the file or keep a descriptor alive.
static void activate(unsigned app) {
  if (d.page != HOME && d.page != CHOOSE && d.home != app) d.previous = d.home;
  d.switching = d.hidden = 0;
  if (app && (d.page == BROWSE || d.page == PREVIEW)) {
    d.resume = d.page;
    d.resume_scroll = d.scroll;
    d.resume_message = d.message;
  }
  d.home = app;
  d.message = 0;
  if (!app) {
    if (d.resume == HOME) d.page = VOLUMES;
    else {
      d.page = d.resume;
      d.resume = HOME;
      d.message = d.resume_message;
      d.scroll = d.resume_scroll;
      if (d.page == PREVIEW) wrap(preview, length);
    }
  } else if (app == 1) notes();
  else if (app == 2) {
    d.page = SYSTEM;
    ui_number(d.used, ram_used_kib());
  } else leave();
}

// Returning to the foreground app through the switcher must not reset Files.
// A direct F1 from visible Files still goes back to the volume list.
static void select_task(unsigned app) {
  if ((d.switching || d.hidden) && d.page != HOME && d.home == app)
    d.switching = d.hidden = 0;
  else activate(app);
}

static void open_selection(void) {
  if (d.page == CHOOSE) {
    if (d.choice == 2) leave();
    else {
      d.graphical = d.choice;
      d.page = HOME;
    }
  } else if (d.page == HOME) activate(d.home);
  else if (d.page == VOLUMES) folder();
  else if (d.page == BROWSE) view();
}

void ui_help(void) {
  con_puts("ui menu|tui|gui|toggle|home|prev|next|open|back|refresh|note TEXT|status|exit\r\n");
}

int ui_active(void) { return active; }

// Only the foreground task accepts input. A second tile uses the other
// app's cached view and never opens a file or runs the app in parallel.
unsigned ui_companion(const struct desktop *d) {
  const struct ui_origin *w = &d->windows[d->home];
  if (w->side && !w->maximized) {
    for (unsigned i = 0; i < UI_TASKS; ++i) {
      const struct ui_origin *other = &d->windows[i];
      if (other->side && other->side != w->side && !other->maximized) return i;
    }
  }
  return UI_TASKS;
}

static void status(void) {
  static const char *const pages[] = {"Home", "Volumes", "Folder", "Preview", "Notes", "System"};
  if (!active) { con_puts("UI Shell\r\n"); return; }
  if (d.apps.mode) {
    if (d.apps.mode == APPS_OUTPUT) {
      char number[11];
      con_puts("UI GUI Output ");
      con_puts(d.output.name);
      con_putc(' ');
      ui_number(number,d.output.page+1);
      con_puts(number);
      con_putc('/');
      ui_number(number,d.output.pages);
      con_puts(number);
    } else if (d.apps.mode == APPS_FORGET) {
      con_puts("UI GUI Clear Recent");
    } else if (d.apps.mode == APPS_CONFIRM) {
      con_puts("UI GUI Confirm ");
      con_puts(d.apps.items[d.apps.index].name);
      con_puts(d.apps.invalid_args ? " Invalid" : " Args");
      if (d.apps.args[0]) {
        con_putc(' ');
        con_puts(d.apps.args);
      }
    } else {
      char number[11];
      con_puts("UI GUI Apps ");
      ui_number(number,d.apps.count ? d.apps.index+1 : 0);
      con_puts(number);
      con_putc('/');
      ui_number(number,d.apps.count);
      con_puts(number);
      if (d.apps.catalog == APPS_PINNED) con_puts(" Pinned");
      if (d.apps.catalog == APPS_RECENT) con_puts(" Recent");
    }
    con_puts(" [HD]\r\n");
    return;
  }
  if (d.switching || d.hidden) {
    con_puts(d.switching ? "UI GUI Switcher " : "UI GUI Desktop ");
    con_puts(ui_apps[d.switching ? d.focus : d.home]);
    con_puts(" [HD]\r\n");
    return;
  }
  if (d.page == CHOOSE) {
    static const char *const choices[] = {"TUI", "GUI", "Shell"};
    con_puts("UI Menu ");
    con_puts(choices[d.choice]);
    con_puts("\r\n");
    return;
  }
  con_puts(d.graphical ? "UI GUI " : "UI TUI ");
  con_puts(pages[d.page]);
  if (d.page == HOME) { con_putc(' '); con_puts(ui_apps[d.home]); }
  else if (d.page == VOLUMES) { con_putc(' '); con_puts(ui_volumes[d.volume]); }
  else if (d.page == BROWSE || d.page == PREVIEW) {
    char number[11];
    unsigned index = d.page == BROWSE ? d.index : d.scroll / UI_LINES;
    unsigned count = d.page == BROWSE ? d.count : (d.lines + UI_LINES - 1) / UI_LINES;
    ui_number(number, count ? index + 1 : 0);
    con_putc(' ');
    con_puts(number);
    con_putc('/');
    ui_number(number, count);
    con_puts(number);
  }
  if (d.message) { con_puts(" - "); con_puts(d.message); }
  if (d.graphical && video_wide_showing()) {
    if (d.page != HOME) {
      const struct ui_origin *w = &d.windows[d.home];
      if (w->maximized) con_puts(" @max");
      else if (w->side) {
        con_puts(w->side == SNAP_LEFT ? " @left" : " @right");
        unsigned other = ui_companion(&d);
        if (other < UI_TASKS) { con_putc('+'); con_puts(ui_apps[other]); }
      } else if (w->x != UI_WIN_X || w->y != UI_WIN_Y) {
        char number[11];
        con_puts(" @");
        ui_number(number,w->x);
        con_puts(number);
        con_putc(',');
        ui_number(number,w->y);
        con_puts(number);
      }
    }
    con_puts(" [HD]");
  }
  con_puts("\r\n");
}

static void begin(char *note) {
  if (active) return;
  d.note = note;
  d.output.pages = 0;
  d.home = d.volume = d.graphical = 0;
  for (unsigned i = 0; i < UI_TASKS; ++i) {
    d.windows[i].x = UI_WIN_X;
    d.windows[i].y = UI_WIN_Y;
    d.windows[i].maximized = 0;
    d.windows[i].side = FLOATING;
  }
  workspace();
  console_suspend();
  console_overlay(1);
  active = 1;
}

static void draw(void) {
  if (!active) return;
  if (d.page != CHOOSE && d.graphical) {
    if (!ui_gui(&d)) leave();
  } else ui_tui(&d);
  if (video_type() != VIDEO_DIRECT) leave();
}

static void choose(void) {
  workspace();
  d.choice = d.graphical;
  d.page = CHOOSE;
}

// Do not wait for input during boot. All ordinary shell commands still work.
void ui_boot(char *note) {
  if (video_type() != VIDEO_DIRECT) return;
  begin(note);
  choose();
  draw();
}

static int verb(const char *s, const char *word) {
  while (*word) if (*s++ != *word++) return 0;
  return !*s || *s == ' ';
}

// Accept canonical decimal only. Check each digit against the small
// coordinate limit before another multiply, even for oversized input.
static int coordinate(const char **p, unsigned limit, unsigned *value) {
  const char *s = *p;
  if (*s < '0' || *s > '9') return 0;
  if (*s == '0' && s[1] >= '0' && s[1] <= '9') return 0;
  unsigned n = 0;
  do {
    n = n*10 + (*s++ - '0');
    if (n > limit) return 0;
  } while (*s >= '0' && *s <= '9');
  *value = n;
  *p = s;
  return 1;
}

static int wide_desktop(void) {
  return active && d.graphical && d.page != CHOOSE && video_wide_showing();
}

// The query and launch target are independent. No arguments, path separators
// or shell syntax are accepted from either filenames or search text.
static int word_char(unsigned ch) {
  return (ch >= 'a' && ch <= 'z') || (ch >= 'A' && ch <= 'Z') ||
         (ch >= '0' && ch <= '9') || ch == '_' || ch == '-' || ch == '.' || ch == '+';
}

static unsigned word_length(const char *s) {
  unsigned n = 0;
  while (*s) if (++n > UI_APP_NAME || !word_char(*s++)) return 0;
  return n;
}

// run_app splits up to eight words including argv[0]. Require an exact
// one-line preview and disarm the old command even if the edit is rejected.
static void edit_args(const char *line) {
  struct ui_launcher *p = &d.apps;
  p->args[0] = 0;
  p->invalid_args = 1;
  if (*line == ' ') return;
  const char *s = line+4;
  if (*s) {
    ++s;
    if (!*s) return;
  }
  unsigned n = 0, words = 1;
  while (s[n]) {
    if (n == UI_APP_ARGS) return;
    if (s[n] == ' ') {
      if (!n || !s[n+1] || s[n+1] == ' ' || ++words > 7) return;
    } else if (!word_char(s[n]) && s[n] != '/') return;
    ++n;
  }
  memcpy(p->args,s,n+1);
  p->invalid_args = 0;
}

static char lower(char c) { return c >= 'A' && c <= 'Z' ? c+32 : c; }

// A RAMFS program can share a name with a built-in or differ from another
// filename only by case. Never identify a favorite by its visible row.
static unsigned find_app(const struct ui_result *items, unsigned count,
                         unsigned app, const char *name) {
  for (unsigned i = 0; i < count; ++i)
    if (items[i].app == app && same(items[i].name,name)) return i;
  return count;
}

enum app_match { APP_MISS, APP_SUBSTRING, APP_PREFIX, APP_EXACT };
struct app_order { unsigned exact_end, prefix_end, pins_end; };

static enum app_match match_name(const char *name, const char *query, uint8_t *offset) {
  for (const char *p = name; *p; ++p) {
    unsigned i = 0;
    while (query[i] && lower(query[i]) == lower(p[i])) ++i;
    if (query[i]) continue;
    *offset = (uint8_t)(p-name);
    if (p != name) return APP_SUBSTRING;
    return p[i] ? APP_PREFIX : APP_EXACT;
  }
  return APP_MISS;
}

static void add_result(struct app_order *order, const char *name, unsigned app) {
  unsigned n = word_length(name);
  unsigned at = d.apps.count;
  if (!n || at >= UI_APP_LIMIT) return;
  uint8_t offset = 0;
  unsigned pins = d.apps.pin_count;
  unsigned pin = find_app(d.apps.pins,pins,app,name);
  int pinned = pin < pins;
  if (d.apps.catalog == APPS_PINNED && !pinned) return;
  if (*d.apps.query) {
    enum app_match match = match_name(name,d.apps.query,&offset);
    if (match == APP_MISS) return;
    // Append to each group in discovery order. An exact insertion also
    // pushes the end of the prefix group one slot to the right.
    if (d.apps.catalog != APPS_RECENT && (match == APP_PREFIX || match == APP_EXACT)) {
      at = order->prefix_end++;
      if (match == APP_EXACT) at = order->exact_end++;
    }
  } else if (pinned && d.apps.catalog != APPS_RECENT) {
    at = order->pins_end++;
    // Only an explicit move replaces discovery order. Never reorder search
    // results or the independent Recent list. At most eight pins can move.
    while (d.apps.pins_ordered && at) {
      const struct ui_result *prev = &d.apps.items[at-1];
      if (find_app(d.apps.pins,pins,prev->app,prev->name) < pin) break;
      --at;
    }
  }
  struct ui_result *r = &d.apps.items[at];
  if (at < d.apps.count) memmove(r+1,r,(d.apps.count-at)*sizeof *r);
  ++d.apps.count;
  r->app = app;
  r->match_at = offset;
  r->pinned = pinned;
  memcpy(r->name,name,n+1);
}

#define PROGRAMS "/ram/bin"
_Static_assert(sizeof PROGRAMS + UI_APP_NAME + 1 + UI_APP_ARGS + 1 <= 64,
               "reviewed command must fit run_app");
static int executable(char *path, const char *name) {
  unsigned n = word_length(name);
  if (!n) return 0;
  memcpy(path,PROGRAMS "/",sizeof PROGRAMS);
  memcpy(path+sizeof PROGRAMS,name,n+1);
  return ram_executable(path);
}

static void drop_pin(unsigned i) {
  struct ui_launcher *p = &d.apps;
  --p->pin_count;
  if (i < p->pin_count) memmove(&p->pins[i],&p->pins[i+1],(p->pin_count-i)*sizeof *p->pins);
}

static unsigned prune_apps(struct ui_result *list, unsigned count) {
  char path[sizeof PROGRAMS + UI_APP_NAME+1];
  // Preserve recency and ignore the active query when checking eligibility.
  unsigned kept = 0;
  for (unsigned i = 0; i < count; ++i) {
    if (list[i].app == UI_TASKS && !executable(path,list[i].name)) continue;
    if (i != kept) memcpy(&list[kept],&list[i],sizeof *list);
    ++kept;
  }
  return kept;
}

static void remember_app(const struct ui_result *item) {
  struct ui_launcher *p = &d.apps;
  unsigned at = find_app(p->recent,p->recent_count,item->app,item->name);
  if (at == UI_RECENT_LIMIT) --at;  // Drop the oldest only for a new entry.
  else if (at == p->recent_count) ++p->recent_count;
  if (at) memmove(p->recent+1,p->recent,at*sizeof *item);
  memcpy(p->recent,item,sizeof *item);
}

static void search_apps(void) {
  struct app_order order = {0};
  struct ui_launcher *p = &d.apps;
  p->pin_count = prune_apps(p->pins,p->pin_count);
  if (!p->pin_count) p->pins_ordered = 0;
  p->recent_count = prune_apps(p->recent,p->recent_count);
  p->mode = APPS_LIST;
  p->count = p->index = 0;
  if (p->catalog == APPS_RECENT) {
    // Filtering and pinning must not move a later launch down this list.
    for (unsigned i = 0; i < p->recent_count; ++i)
      add_result(&order,p->recent[i].name,p->recent[i].app);
    return;
  }
  for (unsigned i = 0; i < UI_TASKS; ++i) add_result(&order,ui_apps[i],i);
  int fd = fs_open(PROGRAMS,XOS_O_DIRECTORY);
  if (fd < 0) return;
  struct xos_dirent entry;
  char path[sizeof PROGRAMS + UI_APP_NAME+1];
  while (fs_getdents(fd,&entry) > 0) {
    if (entry.type == XOS_DT_REG && executable(path,entry.name))
      add_result(&order,entry.name,UI_TASKS);
  }
  fs_close(fd);
}

// Follow an item across a list rebuild. If it was removed, keep the
// nearest surviving row on the same page when possible.
static void refocus_app(const struct ui_result *item, unsigned fallback) {
  struct ui_launcher *p = &d.apps;
  struct ui_result selected;
  memcpy(&selected,item,sizeof selected);
  search_apps();
  if (!p->count) return;
  unsigned i = find_app(p->items,p->count,selected.app,selected.name);
  if (i == p->count) i = fallback < p->count ? fallback : p->count-1;
  p->index = i;
}

static void toggle_catalog(enum ui_catalog catalog) {
  struct ui_launcher *p = &d.apps;
  // An immediate return from an empty or filtered list restores even a
  // hidden app. Explicit navigation overrides that choice.
  if (p->catalog == APPS_ALL || !p->return_to.name[0]) {
    if (p->count) memcpy(&p->return_to,&p->items[p->index],sizeof p->return_to);
    else p->return_to.name[0] = 0;
  }
  p->catalog = p->catalog == catalog ? APPS_ALL : catalog;
  refocus_app(&p->return_to,0);
}

static int move_pin(int up) {
  struct ui_launcher *p = &d.apps;
  unsigned i = p->index;
  if (p->catalog != APPS_PINNED || *p->query || p->count < 2 ||
      (up ? !i : i+1 >= p->count)) return 0;
  // A disappearing program must not let this gesture move a different row.
  p->pin_count = prune_apps(p->pins,p->pin_count);
  if (p->count != p->pin_count) {
    refocus_app(&p->items[i],i);
    return 1;
  }
  unsigned dest = up ? i-1 : i+1;
  // On the first move the visible order can differ from insertion order.
  memcpy(p->pins,p->items,p->count*sizeof *p->pins);
  memcpy(&p->pins[dest],&p->items[i],sizeof *p->pins);
  memcpy(&p->pins[i],&p->items[dest],sizeof *p->pins);
  p->pins_ordered = 1;
  p->return_to.name[0] = 0;
  refocus_app(&p->items[i],dest);
  return 1;
}

static int toggle_pin(void) {
  struct ui_launcher *p = &d.apps;
  if (!p->count) return 0;
  const struct ui_result *selected = &p->items[p->index];
  char path[sizeof PROGRAMS + UI_APP_NAME+1];
  if (selected->app == UI_TASKS && !executable(path,selected->name)) {
    refocus_app(selected,p->index);
    return 1;
  }
  if (p->pin_count == UI_PIN_LIMIT) p->pin_count = prune_apps(p->pins,p->pin_count);
  unsigned i = find_app(p->pins,p->pin_count,selected->app,selected->name);
  if (i < p->pin_count) drop_pin(i);
  else if (p->pin_count < UI_PIN_LIMIT) memcpy(&p->pins[p->pin_count++],selected,sizeof *selected);
  else return 0;
  // When unpinning the last visible row, Tab can still find it in All.
  if (p->catalog == APPS_PINNED) memcpy(&p->return_to,selected,sizeof *selected);
  refocus_app(selected,p->index);
  if (p->count) p->return_to.name[0] = 0;
  return 1;
}

// Store the last six pages of the UART stream, independent of screen escapes
// and the desktop file preview. Start a row lazily so a final CRLF, including
// one after exactly UI_OUT_WIDTH bytes, does not add an empty page.
static void capture_output(char c) {
  struct ui_output *o = &d.output;
  if (c == '\r' || c == 30) return;
  if (!o->count || o->column > UI_OUT_WIDTH || (o->column == UI_OUT_WIDTH && c != '\n')) {
    if (o->count < UI_OUT_LINES) ++o->count;
    else {
      o->first = (o->first+1)%UI_OUT_LINES;
      o->clipped = 1;
    }
    o->column = 0;
  }
  char *line = o->lines[(o->first+o->count-1)%UI_OUT_LINES];
  if (c == '\n') {
    line[o->column] = 0;
    o->column = UI_OUT_WIDTH+1;
  } else {
    if (c == '\t') {
      do line[o->column++] = ' '; while (o->column < UI_OUT_WIDTH && (o->column & 3));
    } else line[o->column++] = c >= 32 && c <= 126 ? c : '.';
    line[o->column] = 0;
  }
}

static void run_program(char *path, const struct ui_result *item) {
  struct ui_output *o = &d.output;
  memcpy(o->name,item->name,word_length(item->name)+1);
  o->first = o->count = o->column = o->clipped = 0;
  leave();
  console_capture(capture_output);
  int entered = run_app(path,1,0);
  console_capture(0);
  if (entered) remember_app(item);
  if (!video_wide()) return;  // Keep the serial shell usable after a video failure.
  o->pages = o->count ? (o->count+UI_OUT_ROWS-1)/UI_OUT_ROWS : 1;
  o->page = o->pages-1;
  // Reclaim the console without starting a new workspace or reopening files.
  console_suspend();
  console_overlay(1);
  active = 1;
  if (d.page == SYSTEM) ui_number(d.used,ram_used_kib());
  d.apps.mode = APPS_OUTPUT;
}

// Page keys clamp instead of wrapping like next/prev. Keep the filtered
// list intact and leave opening the selection to a separate action.
static int jump_app(const char *a) {
  struct ui_launcher *p = &d.apps;
  if (p->mode != APPS_LIST || p->count < 2) return 0;
  unsigned i = p->index, last = p->count-1;
  if (*a == 'f') i = 0;
  else if (*a == 'l') i = last;
  else if (a[4] == 'u') i = i > UI_APP_ROWS ? i-UI_APP_ROWS : 0;
  else i = i+UI_APP_ROWS < last ? i+UI_APP_ROWS : last;
  if (i == p->index) return 0;
  p->return_to.name[0] = 0;
  p->index = i;
  return 1;
}

// Modal input never falls through to the window behind the overlay. A result
// click only opens a review card. Enter and repeated clicks cannot run an ELF.
static int app_action(const char *a) {
  struct ui_launcher *p = &d.apps;
  if (p->mode == APPS_OUTPUT) {
    if (same(a,"open") || same(a,"back")) p->mode = APPS_CLOSED;
    else if (same(a,"prev") && d.output.page) --d.output.page;
    else if (same(a,"next") && d.output.page+1 < d.output.pages) ++d.output.page;
    else return 0;
  } else if (same(a,"output")) {
    if (p->mode || !d.output.pages || !wide_desktop() || d.switching) return 0;
    p->mode = APPS_OUTPUT;
  } else if (same(a,"apps")) {
    if (p->mode) {
      p->args[0] = p->invalid_args = 0;
      p->mode = APPS_CLOSED;
    }
    else if (wide_desktop() && !d.switching) {
      p->catalog = APPS_ALL;
      p->query[0] = 0;
      search_apps();
    } else return 0;
  } else if (!p->mode) return 0;
  else if (same(a,"back")) {
    p->args[0] = p->invalid_args = 0;
    p->mode = p->mode == APPS_LIST ? APPS_CLOSED : APPS_LIST;
  } else if (p->mode == APPS_FORGET) {
    // A separate acknowledgement cannot open an app or confirm a launch.
    if (!same(a,"forget all")) return 0;
    memset(p->recent,0,sizeof p->recent);
    p->recent_count = p->count = p->index = 0;
    p->mode = APPS_LIST;
  } else if (p->mode == APPS_CONFIRM) {
    if (!same(a,"launch") || p->invalid_args) return 0;
    const struct ui_result *r = &p->items[p->index];
    char command[64];
    if (r->app != UI_TASKS || !executable(command,r->name)) {
      p->args[0] = 0;
      search_apps();
    } else {
      if (p->args[0]) {
        unsigned n = sizeof PROGRAMS + word_length(r->name);
        command[n] = ' ';
        memcpy(command+n+1,p->args,sizeof p->args);
      }
      run_program(command,r);
    }
  } else if (same(a,"favorites")) {
    toggle_catalog(APPS_PINNED);
  } else if (same(a,"recent")) {
    toggle_catalog(APPS_RECENT);
  } else if (same(a,"forget")) {
    if (p->catalog != APPS_RECENT || !p->count) return 0;
    p->mode = APPS_FORGET;
  } else if (same(a,"pinup") || same(a,"pindown")) {
    return move_pin(same(a,"pinup"));
  } else if (same(a,"pin")) {
    return toggle_pin();
  } else if (verb(a,"find") || same(a,"refresh")) {
    if (*a == 'f') {
      const char *query = a[4] ? a+5 : "";
      unsigned n = word_length(query);
      if (*query && !n) return 0;
      memcpy(p->query,query,n+1);
      p->return_to.name[0] = 0;
    } else if (p->catalog != APPS_ALL && p->count) {
      refocus_app(&p->items[p->index],p->index);
      return 1;
    }
    search_apps();
  } else if (same(a,"next") || same(a,"prev")) {
    if (p->count < 2) return 0;
    p->return_to.name[0] = 0;
    p->index = cycle(p->index,p->count,*a == 'n');
  } else if (same(a,"open") || verb(a,"pick")) {
    if (!p->count) return 0;
    if (*a == 'p') {
      if (a[4] != ' ' || a[5] < '1' || a[5] > '0'+UI_APP_ROWS || a[6]) return 0;
      unsigned i = p->index/UI_APP_ROWS*UI_APP_ROWS + (a[5]-'1');
      if (i >= p->count) return 0;
      p->index = i;
    }
    p->return_to.name[0] = 0;
    unsigned app = p->items[p->index].app;
    if (app == UI_TASKS) p->mode = APPS_CONFIRM;
    else {
      p->mode = APPS_CLOSED;
      if (d.page != HOME && app == d.home) d.hidden = 0;
      else activate(app);
      remember_app(&p->items[p->index]);
    }
  } else return 0;
  return 1;
}

// Only focus changes while browsing the switcher. Cancel can redraw the
// exact previous view, including Show Desktop, without holding a second frame.
static void switch_task(int forward) {
  if (!wide_desktop()) return;
  if (d.switching) {
    unsigned old = d.focus;
    d.focus = cycle(old, UI_TASKS, forward);
    if (ui_wide_move(&d, old)) return;
  } else {
    d.switching = 1;
    if (d.page == HOME) d.focus = d.home < UI_TASKS ? d.home : 0;
    else d.focus = d.previous < UI_TASKS ? d.previous : cycle(d.home, UI_TASKS, 1);
  }
  draw();
}

// No state changes for malformed input, hidden rows or actions arriving
// outside a visible HD window. Row numbers are relative to the drawn page.
static int window_action(const char *a) {
  if (d.switching || d.hidden || d.page == HOME || !wide_desktop()) return 0;
  struct ui_origin *w = &d.windows[d.home];
  if (same(a,"maximize")) {
    w->maximized = !w->maximized;
  } else if (*a == 's') {
    enum ui_side side = same(a,"snap left") ? SNAP_LEFT :
                        same(a,"snap right") ? SNAP_RIGHT : FLOATING;
    if (!side) return 0;
    if (side == w->side && !w->maximized) side = FLOATING;
    // Exchange occupied halves. Snapping a floating app displaces the old
    // occupant to its own saved floating position.
    if (side) {
      for (unsigned i = 0; i < UI_TASKS; ++i)
        if (d.windows[i].side == side) d.windows[i].side = w->side;
    }
    w->maximized = 0;
    w->side = side;
  } else if (*a == 'm') {
    unsigned x, y;
    if (w->maximized || w->side || a[4] != ' ') return 0;
    a += 5;
    if (!coordinate(&a,UI_MAX_X,&x) || *a++ != ' ' ||
        !coordinate(&a,UI_MAX_Y,&y) || *a || y < UI_MIN_Y) return 0;
    if (w->x == x && w->y == y) return 0;
    w->x = x;
    w->y = y;
  } else {
    unsigned rows = w->maximized || w->side ? UI_MAX_ROWS : UI_ROWS;
    if (a[3] != ' ' || a[4] < '1' || (unsigned)(a[4]-'0') > rows || a[5]) return 0;
    unsigned row = a[4] - '1';
    if (d.page == VOLUMES && row < 3) d.volume = row;
    else if (d.page == BROWSE) {
      unsigned at = d.index/rows*rows + row;
      if (at >= d.count) return 0;
      d.index = at;
    } else return 0;
    open_selection();
  }
  return 1;
}

// The shell owns the protocol. Probes and dumps leave the selected view intact.
int ui_command(const char *line, char *note) {
  if (same(line, "tui")) line = "ui tui";
  else if (same(line, "gui")) line = "ui gui";
  else if (active && d.page == CHOOSE) {
    if (same(line, "1")) line = "ui tui";
    if (same(line, "2")) line = "ui gui";
    if (same(line, "3")) line = "ui exit";
  }
  if (line[0] != 'u' || line[1] != 'i' || (line[2] && line[2] != ' ')) {
    if (*line && !same(line, "info") && !same(line, "help") && !same(line, "screen info") &&
        !same(line, "screen dump") && !same(line, "fb dump")) leave();
    return 0;
  }
  const char *a = line + 2;
  while (*a == ' ') ++a;
  if (same(a, "status")) { status(); return 1; }
  if (same(a, "dump")) {
    if (active && d.graphical && video_wide_showing()) ui_wide_dump();
    else con_puts("HD desktop inactive\r\n");
    return 1;
  }
  if (same(a, "exit")) { leave(); status(); return 1; }
  if (verb(a,"args")) {
    if (d.apps.mode == APPS_CONFIRM) {
      edit_args(line+3);
      draw();
    }
    status();
    return 1;
  }
  if (same(a,"first") || same(a,"last") || same(a,"pageup") || same(a,"pagedown")) {
    if (a == line+3 && jump_app(a)) draw();
    status();
    return 1;
  }
  if (d.apps.mode || same(a,"apps") || same(a,"output") || same(a,"pin") ||
      same(a,"pinup") || same(a,"pindown") ||
      same(a,"favorites") || same(a,"recent") || verb(a,"forget") ||
      verb(a,"pick") || verb(a,"find") || verb(a,"launch")) {
    if (a == line+3 && app_action(a)) draw();
    status();
    return 1;
  }
  if (same(a, "switch") || (d.switching && (same(a,"next") || same(a,"prev")))) {
    switch_task(*a != 'p');
    status();
    return 1;
  }
  // Show Desktop hides the window without entering the launcher or changing
  // its selection. The hidden view has no live rows or scroll targets.
  if (same(a, "desktop")) {
    if (!d.switching && d.page != HOME && wide_desktop()) {
      d.hidden = !d.hidden;
      draw();
    }
    status();
    return 1;
  }
  if (verb(a,"move") || verb(a,"row") || same(a,"maximize") || verb(a,"snap")) {
    if (a == line+3 && window_action(a)) draw();
    status();
    return 1;
  }
  if (video_type() != VIDEO_DIRECT) { con_puts("UI requires video C2\r\n"); return 1; }
  if (!*a || same(a, "menu")) {
    begin(note);
    choose();
  } else if (same(a, "tui") || same(a, "gui") || same(a, "toggle")) {
    begin(note);
    if (d.page == CHOOSE) { d.page = HOME; d.graphical = 0; }
    d.graphical = same(a, "toggle") ? !d.graphical : *a == 'g';
    if (!d.graphical) d.switching = d.hidden = 0;
  } else if (same(a, "files") || same(a, "notes") || same(a, "system")) {
    begin(note);
    select_task(*a == 'f' ? 0 : *a == 'n' ? 1 : 2);
  } else if (same(a, "home")) {
    begin(note);
    workspace();
  } else if (!active) { con_puts("Start with ui\r\n"); return 1; }
  else if (d.switching && same(a,"back")) d.switching = 0;
  else if (d.switching && same(a,"open")) select_task(d.focus);
  else if (d.switching && same(a,"refresh")) { status(); return 1; }
  else if (d.hidden && (same(a,"open") || same(a,"back"))) d.hidden = 0;
  else if (d.hidden && (same(a,"prev") || same(a,"next") || same(a,"refresh"))) {
    status();
    return 1;
  } else if (same(a, "next") || same(a, "prev")) {
    unsigned old = d.page == HOME ? d.home : d.page == VOLUMES ? d.volume : d.index;
    move(*a == 'n');
    if (d.graphical && d.page != CHOOSE && ui_gui_move(&d, old)) {
      status();
      return 1;
    }
  } else if (same(a, "back")) {
    if (d.page == CHOOSE) leave();
    else if (d.page == HOME) choose();
    else back();
  } else if (same(a, "open")) open_selection();
  else if (same(a, "refresh") && d.page == BROWSE) refresh(d.index);
  else if (a[0] == 'n' && a[1] == 'o' && a[2] == 't' && a[3] == 'e' && a[4] == ' ') {
    unsigned n = 0;
    while (n < UI_NOTE && a[5+n]) ++n;
    if (n == UI_NOTE) { con_puts("Note too long\r\n"); return 1; }
    memcpy(note, a+5, n+1);
    activate(1);
  } else {
    con_puts("Use ui menu|tui|gui|toggle|home|desktop|switch|maximize|snap left|snap right|apps|find TEXT|first|last|pageup|pagedown|pin|pinup|pindown|favorites|recent|forget [all]|pick N|launch|output|files|notes|system|prev|next|open|back|refresh|note TEXT|move X Y|row N|status|dump|exit\r\n");
    return 1;
  }
  draw();
  status();
  return 1;
}
