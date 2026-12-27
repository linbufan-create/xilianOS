// SPDX-License-Identifier: GPL-3.0-only
// A separate Linux guest builds two tiny, isolated 3.5 local databases.
// Every file is exclusive. Cleanup checks every expected file before unlink.
#include "tools/tool.h"

static char config[] = "[options]\nDBPath = /ram/p00000000\n";
static char path[96] = "/ram/p00000000";
// Keep the pointer test in memory. Clang folds a constant table into BT.
static const volatile struct item { const char *suffix, *text; } items[] = {
  {"", 0},
  {"/c", config},
  {"/local", 0},
  {"/local/star-core-1.2-3", 0},
  {"/local/star-core-1.2-3/desc", "%NAME%\nstar-core\n\n%VERSION%\n1.2-3\n\n"},
  {"/local/star-core-1.2-3/files", "%FILES%\nusr/bin/star\netc/star.conf\n\n"},
  {"/local/alpha-7-1", 0},
  {"/local/alpha-7-1/desc", "%NAME%\nalpha\n\n%VERSION%\n7-1\n\n"},
  {"/local/alpha-7-1/files", "%FILES%\nusr/bin/alpha\n\n"},
  {"/b", 0},
  {"/b/local", 0},
  {"/b/local/star-core-2.0-1", 0},
  {"/b/local/star-core-2.0-1/desc", "%NAME%\nstar-core\n\n%VERSION%\n2.0-1\n\n"},
  {"/b/local/star-core-2.0-1/files", "%FILES%\nusr/bin/star2\n\n"},
};
enum { COUNT = sizeof items / sizeof *items };

static int equal(const char *s, const char *t) {
  while (*s && *s == *t) { ++s; ++t; }
  return *s == *t;
}

static int check(unsigned index, int create) {
  const char *suffix = items[index].suffix;
  const char *text = items[index].text;
  char *p = path + sizeof("/ram/p00000000") - 1;
  while ((*p++ = *suffix++)) {}
  if (!text) return !create || call(39, PTR(path), 0700, 0) == 0;
  char buf[96];
  unsigned n = 0;
  while (text[n]) ++n;
  if (n >= sizeof buf) return 0;
  int fd = call(5, PTR(path), create ? 1|64|128 : 0, 0600);
  if (fd < 0) return 0;
  int ok;
  if (create) {
    ok = call(4, fd, PTR(text), n) == (int)n;
  } else {
    ok = call(3, fd, PTR(buf), n + 1) == (int)n;
    if (ok) {
      buf[n] = 0;
      ok = equal(buf, text);
    }
  }
  if (call(6, fd, 0, 0)) ok = 0;
  if (!ok && create) call(10, PTR(path), 0, 0);
  return ok;
}

static int remove_created(unsigned n) {
  while (n) {
    --n;
    if (!check(n, 0) || call(items[n].text ? 10 : 40, PTR(path), 0, 0)) return 0;
  }
  return 1;
}

int tool_main(int argc, char **argv) {
  if (argc != 3 || (!equal(argv[1], "init") && !equal(argv[1], "clean"))) return 2;
  for (unsigned i = 0; i < 8; ++i) {
    char c = argv[2][i];
    if (!((c >= '0' && c <= '9') || (c >= 'a' && c <= 'f'))) return 2;
    path[6+i] = config[sizeof config-10+i] = c;
  }
  if (argv[2][8]) return 2;
  int create = equal(argv[1], "init");
  for (unsigned i = 0; i < COUNT; ++i) {
    if (!check(i, create)) {
      if (create && !remove_created(i)) return 3;
      return error("Fixture refused\n", 1);
    }
  }
  if (!create && !remove_created(COUNT)) return 3;
  out(create ? "Fixture ready\n" : "Fixture removed\n");
  return 0;
}
