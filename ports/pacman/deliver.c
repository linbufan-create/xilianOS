// SPDX-License-Identifier: GPL-3.0-only
// Transfer bytes, never unpack them. The archive is input to a separate pacman
// ELF invocation. Test roots and end-user package files are exclusive creates.
#include "tools/tool.h"

#ifdef GZIP_PACKAGE
#define INBOX "/ram/local.pkg.tar.gz"
#else
#define INBOX "/ram/local.pkg.tar"
#endif

#ifdef DEMO_ROOT
static char path[64] = "/ram/t00000000";
static const char *const dirs[] = {"", "/bin", "/db", "/db/local"};
#endif
enum { OPEN = 5, READ = 3, WRITE = 4, CLOSE = 6, SEEK = 19, MKDIR = 39,
       RMDIR = 40, UNLINK = 10, EXCLUSIVE = 2 | 64 | 128 };

static int equal(const char *s, const char *t) {
  while (*s && *s == *t) { ++s; ++t; }
  return *s == *t;
}

static int verify(int fd, const unsigned char *data, unsigned size) {
  unsigned char buf[512];
  while (size) {
    unsigned count = size < sizeof buf ? size : sizeof buf;
    if (call(READ, fd, PTR(buf), count) != (int)count) return 0;
    for (unsigned i = 0; i < count; ++i) if (*data++ != buf[i]) return 0;
    size -= count;
  }
  return !call(READ, fd, PTR(buf), 1);
}

static int deliver(const char *file) {
  int fd = call(OPEN, PTR(file), EXCLUSIVE, 0644);
  if (fd < 0) return 0;
  int ok = call(WRITE, fd, PTR(archive), sizeof archive) == sizeof archive &&
           !call(SEEK, fd, 0, 0) && verify(fd, archive, sizeof archive);
  if (!call(CLOSE, fd, 0, 0) && ok) return 1;
  call(UNLINK, PTR(file), 0, 0);
  return 0;
}

#ifdef DEMO_ROOT
static int check(const char *file, const unsigned char *data, unsigned size) {
  int fd = call(OPEN, PTR(file), 0, 0);
  if (fd < 0) return 0;
  int ok = verify(fd, data, size);
  return !call(CLOSE, fd, 0, 0) && ok;
}

static void suffix(const char *s) {
  char *p = path + sizeof "/ram/t00000000" - 1;
  while ((*p++ = *s++)) {}
}

static int undo(unsigned n) {
  int ok = 1;
  while (n) {
    suffix(dirs[--n]);
    if (call(RMDIR, PTR(path), 0, 0)) ok = 0;
  }
  return ok;
}

#endif

int tool_main(int argc, char **argv) {
  if (argc == 2 && equal(argv[1], "put")) {
    if (!deliver(INBOX)) return error("Package transfer refused\n", 1);
    out("Saved " INBOX "\n");
    return 0;
  }
#ifndef DEMO_ROOT
  return 2;
#else
  if (argc != 3) return 2;
  for (unsigned i = 0; i < 8; ++i) {
    char c = argv[2][i];
    if (!((c >= '0' && c <= '9') || (c >= 'a' && c <= 'f'))) return 2;
    path[6+i] = c;
  }
  if (argv[2][8]) return 2;
  unsigned count = sizeof dirs / sizeof *dirs;
  if (equal(argv[1], "init")) {
    unsigned n = 0;
    while (n < count) {
      suffix(dirs[n]);
      if (call(MKDIR, PTR(path), 0755, 0)) break;
      ++n;
    }
    suffix("/a");
    if (n != count || !deliver(path)) {
      if (!undo(n)) return 3;
      return error("Fixture refused\n", 1);
    }
    out("Archive ready\n");
#ifdef VERIFY_FILES
  } else if (equal(argv[1], "check")) {
    for (unsigned i = 0; i < sizeof expected / sizeof *expected; ++i) {
      suffix(expected[i].path);
      if (!check(path, archive + expected[i].offset, expected[i].size)) return 1;
    }
    out("Payload verified\n");
#endif
  } else if (equal(argv[1], "clean")) {
    suffix("/a");
    if (!check(path, archive, sizeof archive) || call(UNLINK, PTR(path), 0, 0) ||
        !undo(count)) return 3;
    out("Fixture removed\n");
  } else return 2;
  return 0;
#endif
}
