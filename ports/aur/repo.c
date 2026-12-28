// SPDX-License-Identifier: GPL-3.0-only
// One single-task RAMFS delivery. Only the separate pacman process installs.
// scripts/aur_repo.py supplies checked data[], entries[] and the bundle marker.
#include "tools/tool.h"

enum { READ = 3, WRITE = 4, OPEN = 5, CLOSE = 6, UNLINK = 10, SEEK = 19,
       MKDIR = 39, RMDIR = 40, DENTS64 = 220, EXCLUSIVE = 2 | 64 | 128,
       DIRECTORY = 0x10000, COUNT = sizeof entries / sizeof *entries };
static const char *const dirs[] = {"", "/bin", "/db", "/db/local", "/repo"};
enum { DIRS = sizeof dirs / sizeof *dirs };
static char path[64] = "/ram/t00000000";
static unsigned base = sizeof "/ram/t00000000" - 1;

static int equal(const char *a, const char *b) {
  while (*a && *a == *b) { ++a; ++b; }
  return *a == *b;
}

// Generated suffixes use at most 23 bytes for the package name.
static unsigned at(const char *suffix) {
  char *p = path + base;
  while ((*p++ = *suffix++)) {}
  return PTR(path);
}

static int verify(int fd, const unsigned char *src, unsigned left) {
  unsigned char buf[512];
  while (left) {
    unsigned n = left < sizeof buf ? left : sizeof buf;
    if (call(READ, fd, PTR(buf), n) != (int)n) return 0;
    for (unsigned i = 0; i < n; ++i) if (*src++ != buf[i]) return 0;
    left -= n;
  }
  return !call(READ, fd, PTR(buf), 1);
}

static int matches(const char *suffix, const unsigned char *src, unsigned size) {
  int fd = call(OPEN, at(suffix), 0, 0);
  if (fd < 0) return 0;
  int ok = verify(fd, src, size);
  return !call(CLOSE, fd, 0, 0) && ok;
}

// -1 means the caller must report an incomplete rollback.
static int save(const char *suffix, const unsigned char *src, unsigned size) {
  int fd = call(OPEN, at(suffix), EXCLUSIVE, 0644);
  if (fd < 0) return 0;
  int ok = call(WRITE, fd, PTR(src), size) == (int)size &&
           !call(SEEK, fd, 0, 0) && verify(fd, src, size);
  if (!call(CLOSE, fd, 0, 0) && ok) return 1;
  return call(UNLINK, at(suffix), 0, 0) ? -1 : 0;
}

// The fixture has a closed layout. Count children other than . and ..
// before deleting anything. The caller separately checks each expected path.
static int children(const char *suffix) {
  int fd = call(OPEN, at(suffix), DIRECTORY, 0);
  if (fd < 0) return -1;
  unsigned char buf[256];
  int count = 0;
  for (;;) {
    int got = call(DENTS64, fd, PTR(buf), sizeof buf);
    if (got <= 0) {
      if (got) count = -1;
      break;
    }
    for (int i = 0; i < got;) {
      if (got-i < 20) { count = -1; break; }
      int n = buf[i+16] | (buf[i+17] << 8);
      if (n < 20 || n > got-i) { count = -1; break; }
      const unsigned char *s = buf+i+19;
      if (!(s[0] == '.' && n >= 21 && (!s[1] || (s[1] == '.' && n >= 22 && !s[2]))))
        ++count;
      i += n;
    }
    if (count < 0) break;
  }
  return call(CLOSE, fd, 0, 0) ? -1 : count;
}

static int refused(void) { return error("Repository refused\n", 1); }
static int incomplete(void) { return error("Repository cleanup failed\n", 3); }

static int remove_files(unsigned files, unsigned directories) {
  int ok = 1;
  while (files) {
    if (call(UNLINK, at(entries[--files].archive), 0, 0)) ok = 0;
  }
  while (directories) {
    unsigned i = --directories;
    if (call(RMDIR, at(base == 4 ? "/repo" : dirs[i]), 0, 0)) ok = 0;
  }
  return ok;
}

static int publish(int private_root) {
  unsigned directories = 0, files = 0;
  int rc = 0;
  if (private_root) {
    while (directories < DIRS) {
      if (call(MKDIR, at(dirs[directories]), 0755, 0)) goto rollback;
      ++directories;
    }
  } else {
    base = 4;
    int result = call(MKDIR, at("/repo"), 0755, 0);
    if (!result) directories = 1;
    else if (result != -17) return refused();
  }
  while (files < COUNT) {
    rc = save(entries[files].archive, data + entries[files].offset, entries[files].size);
    if (rc != 1) goto rollback;
    ++files;
  }
  if (private_root) {
    rc = save("/.aur", marker, sizeof marker-1);
    if (rc != 1) goto rollback;
  }
  out("Repository ready\n");
  return 0;
rollback:
  if (!remove_files(files, directories) || rc < 0) return incomplete();
  return refused();
}

int tool_main(int argc, char **argv) {
  if (argc == 2 && equal(argv[1], "sync")) return publish(0);
  if (argc != 3) return refused();
  for (unsigned i = 0; i < 8; ++i) {
    char c = argv[2][i];
    if (!((c >= '0' && c <= '9') || (c >= 'a' && c <= 'f'))) return refused();
    path[6+i] = c;
  }
  if (argv[2][8]) return refused();
  if (equal(argv[1], "init")) return publish(1);
  if (!matches("/.aur", marker, sizeof marker-1)) return refused();
  if (equal(argv[1], "check")) {
    for (unsigned i = 0; i < COUNT; ++i)
      if (!matches(entries[i].program, data + entries[i].start, entries[i].length))
        return refused();
    out("Payload verified\n");
    return 0;
  }
  if (!equal(argv[1], "clean") || children("") != 4 || children("/bin") != 0 ||
      children("/db") != 1 || children("/db/local") != 0 || children("/repo") != COUNT)
    return refused();
  for (unsigned i = 0; i < COUNT; ++i)
    if (!matches(entries[i].archive, data + entries[i].offset, entries[i].size))
      return refused();
  if (call(UNLINK, at("/.aur"), 0, 0) || !remove_files(COUNT, DIRS)) return incomplete();
  out("Repository removed\n");
  return 0;
}
