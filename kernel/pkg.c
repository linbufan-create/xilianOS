// SPDX-License-Identifier: GPL-3.0-only
// One bundled ELF per package. Only install to volatile RAMFS. There is
// no package script, external repository, dependency resolver or PATH scan.
#include "app.h"
#include "console.h"
#include "vfs.h"
#include <string.h>
#include "../build/tools.inc"

struct package {
  const char *name, *path, *summary;
  const uint8_t *image;
  unsigned size;
};

#define TOOL(name, summary) {#name, "/ram/bin/" #name, summary, tool_##name, sizeof tool_##name}
static const struct package packages[] = {
  TOOL(echo, "Print arguments"),
  TOOL(id, "Show numeric user and group IDs"),
  TOOL(uname, "Show system and machine information"),
  TOOL(wc, "Count lines, words and bytes in a file")
};
#define COUNT (sizeof packages / sizeof packages[0])

static const char *word(const char *s, const char *key) {
  while (*key && *s == *key) { ++s; ++key; }
  if (*key || (*s && *s != ' ')) return NULL;
  while (*s == ' ') ++s;
  return s;
}

static int contains(const char *s, const char *key) {
  if (!*key) return 1;
  for (; *s; ++s) {
    unsigned i = 0;
    while (key[i] && s[i] == key[i]) ++i;
    if (!key[i]) return 1;
  }
  return 0;
}

static int verify(const struct package *p, int fd) {
  uint8_t buf[256];
  if (fs_lseek(fd, 0, 0)) return 0;
  for (unsigned i = 0; i < p->size;) {
    unsigned n = p->size - i;
    if (n > sizeof buf) n = sizeof buf;
    if (fs_read(fd, buf, n) != (int)n || memcmp(buf, p->image+i, n)) return 0;
    i += n;
  }
  return fs_read(fd, buf, 1) == 0;
}

static void install(const struct package *p) {
  if (ram_installed(p->path)) { con_puts("Already installed\r\n"); return; }
  int dir = fs_mkdir("/ram/bin");
  if (dir && dir != -17) { con_puts("Cannot create /ram/bin\r\n"); return; }
  int fd = fs_open(p->path, XOS_O_RDWR | XOS_O_CREAT | XOS_O_EXCL);
  if (fd < 0) {
    if (!dir) fs_remove("/ram/bin", 1);
    con_puts(fd == -17 ? "File exists, not managed\r\n" : "Cannot create package file\r\n");
    return;
  }
  int ok = fs_write(fd, p->image, p->size) == (int)p->size && verify(p, fd);
  if (ok) ram_mark_installed(fs_file(fd));
  fs_close(fd);
  if (!ok) {
    fs_remove(p->path, 0);
    if (!dir) fs_remove("/ram/bin", 1);
    con_puts("Install failed\r\n");
    return;
  }
  con_puts("Installed ");
  con_puts(p->path);
  con_puts("\r\n");
}

void pkg_help(void) {
  con_puts("xpm -Ss [TERM] | -Q [NAME] | -S NAME | -R NAME\r\n");
}

static void manage(const char *args) {
  const char *filter = word(args, "-Ss");
  const char *query = word(args, "-Q");
  const char *add = word(args, "-S");
  const char *remove = word(args, "-R");
  const char *target = add ? add : remove ? remove : query;
  if (!filter && (!target || (!query && !*target))) { pkg_help(); return; }
  unsigned matches = 0;
  for (unsigned i = 0; i < COUNT; ++i) {
    const struct package *p = packages+i;
    if (filter) {
      if (!contains(p->name, filter) && !contains(p->summary, filter)) continue;
    } else if (*target) {
      const char *rest = word(target, p->name);
      if (!rest || *rest) continue;
    }
    if (add) { install(p); return; }
    int owned = ram_installed(p->path);
    if (remove) {
      if (!owned) con_puts("Not installed\r\n");
      else if (fs_remove(p->path, 0)) con_puts("Remove failed\r\n");
      else con_puts("Removed\r\n");
      return;
    }
    if (query && !owned) continue;
    con_puts(p->name);
    con_puts(" 1-1");
    if (filter) {
      if (owned) con_puts(" [installed]");
      con_puts("  ");
      con_puts(p->summary);
    }
    con_puts("\r\n");
    ++matches;
  }
  if (!matches) con_puts(query ? "Not installed\r\n" : "No matching package\r\n");
}

int pkg_shell(char *line) {
  // The separately built Arch client runs as a Linux ELF, outside XPM.
  // Keep lookup fixed to RAMFS, regardless of the current directory.
  if (word(line, "xaur") && ram_executable("/ram/xaur")) {
    run_app(line, 1, "/ram/xaur");
    return 1;
  }
  if (word(line, "pacman")) {
    if (!ram_executable(XOS_PACMAN_PATH)) {
      con_puts("Stage the pacman ELF with scripts/stage_pacman.ps1\r\n");
    } else run_app(line, 1, XOS_PACMAN_PATH);
    return 1;
  }
  const char *args = word(line, "xpm");
  if (args) { manage(args); return 1; }
  for (unsigned i = 0; i < COUNT; ++i) {
    const struct package *p = packages+i;
    if (!word(line, p->name)) continue;
    if (!ram_installed(p->path)) {
      con_puts("Install with xpm -S ");
      con_puts(p->name);
      con_puts("\r\n");
    } else run_app(line, 1, p->path);
    return 1;
  }
  return 0;
}
