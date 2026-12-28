// SPDX-License-Identifier: GPL-3.0-only
// Single-task XilianOS RAMFS only. stage_pacman.ps1 supplies pacman_image.
#include "tools/tool.h"
#include "fingerprint.h"

// The live regression builds an isolated copy under a fresh test root.
#ifdef PM_STAGE_FIXTURE
#define ROOT "/ram/t" PM_STAGE_FIXTURE
#else
#define ROOT "/ram"
#endif
#define LOCAL ROOT "/db/local"
#define PKG LOCAL "/pacman-3.5.4-1"
static const unsigned char config[] = PM_BOOT_CONFIG;
_Static_assert(sizeof pacman_image <= PM_BOOT_SIZE_MAX, "oversized pacman");
#define DESC_HEAD "%NAME%\npacman\n\n%VERSION%\n3.5.4-1\n\n%XOSBOOT%\n"
// At most three 10-digit integers, three spaces, a 10-byte name
// and a newline per row, followed by a blank line.
static char desc[sizeof DESC_HEAD + 2 * 44] = DESC_HEAD;

static char *decimal(char *p, unsigned value) {
  char digits[10];
  unsigned n = 0;
  do {
    digits[n++] = '0' + value % 10;
    value /= 10;
  } while (value);
  while (n) *p++ = digits[--n];
  *p++ = ' ';
  return p;
}

static char *record(char *p, const char *name, const unsigned char *bytes,
                    unsigned size, unsigned mode) {
  p = decimal(p, size);
  p = decimal(p, mode);
  p = decimal(p, pm_checksum_update(PM_CHECKSUM_INIT, bytes, size));
  while (*name) *p++ = *name++;
  *p++ = '\n';
  return p;
}

static unsigned describe(void) {
  char *p = desc + sizeof DESC_HEAD - 1;
  p = record(p, "bin/pacman", pacman_image, sizeof pacman_image, 0755);
  p = record(p, "pm.conf", config, sizeof config - 1, 0644);
  *p++ = '\n';
  return (unsigned)(p - desc);
}

static const char files[] = "%FILES%\nbin/pacman\npm.conf\n\n";

// A reused bin directory is skipped. Everything else must be created
// exclusively, in order, so the exact prefix to undo is always known.
static const struct item {
  const char *path;
  // Keep the directory test as a pointer load. Clang otherwise emits BT.
  const void *volatile data;
  unsigned size, mode;
} items[] = {
  { ROOT "/bin", 0, 0, 0755 },
  { ROOT "/db", 0, 0, 0755 },
  { ROOT "/pm.conf", config, sizeof config - 1, 0644 },
  { LOCAL, 0, 0, 0755 },
  { PKG, 0, 0, 0755 },
  { PKG "/desc", desc, 0, 0644 },
  { PKG "/files", files, sizeof files - 1, 0644 },
  { ROOT "/bin/pacman", pacman_image, sizeof pacman_image, 0755 }
};
enum { COUNT = sizeof items / sizeof *items };
enum { READ = 3, WRITE = 4, OPEN = 5, CLOSE = 6, UNLINK = 10, LSEEK = 19,
       MKDIR = 39, RMDIR = 40, LSTAT64 = 196, CREATE_EXCLUSIVE_RW = 2 | 64 | 128 };

// Return the file type, or a negative Linux errno. Never follow a symlink
// in place of a directory, including when testing the guest on Linux.
static int kind(const char *path) {
  u32 st[24];
  int rc = call(LSTAT64, PTR(path), PTR(st), 0);
  return rc < 0 ? rc : (int)(st[4] & 0170000);
}

static int write_and_check(int fd, const unsigned char *image, unsigned size) {
  for (unsigned i = 0; i < size;) {
    int n = call(WRITE, fd, PTR(image + i), size - i);
    if (n <= 0) return n ? n : -5;
    i += n;
  }
  int rc = call(LSEEK, fd, 0, 0);
  if (rc) return rc < 0 ? rc : -5;
  unsigned char buf[512];
  for (unsigned i = 0; i < size;) {
    unsigned count = size - i;
    if (count > sizeof buf) count = sizeof buf;
    int n = call(READ, fd, PTR(buf), count);
    if (n <= 0) return n ? n : -5;
    for (int j = 0; j < n; ++j)
      if (buf[j] != image[i++]) return -5;
  }
  rc = call(READ, fd, PTR(buf), 1);
  return rc > 0 ? -5 : rc;
}

static int report(const char *path, int rc) {
  emit(2, rc == -17 ? "pacman stage refused: " : "pacman stage failed: ");
  emit(2, path);
  if (rc != -17) {
    char digits[12];
    unsigned n = 11, value = (unsigned)-rc;
    digits[n] = 0;
    do { digits[--n] = '0' + value % 10; value /= 10; } while (value);
    emit(2, " (errno ");
    emit(2, digits + n);
    emit(2, ")");
  }
  return error("\n", 1);
}

int tool_main(int argc, char **argv) {
  (void)argv;
  if (argc != 1) return error("pacman stage takes no arguments\n", 2);
  int rc = kind(ROOT);
  if (rc != 0040000) return report(ROOT, rc < 0 ? rc : -20);
  // Detect conflicts before allocating any nodes. Exclusive creates below
  // remain authoritative, even if a name appears after this check.
  for (unsigned i = 1; i <= 2; ++i) {
    rc = kind(items[i].path);
    if (rc != -2) return report(items[i].path, rc < 0 ? rc : -17);
  }
  rc = kind(items[0].path);
  if (rc != -2 && rc != 0040000) return report(items[0].path, rc < 0 ? rc : -17);
  unsigned first = rc == 0040000;
  if (first) {
    rc = kind(items[COUNT-1].path);
    if (rc != -2) return report(items[COUNT-1].path, rc < 0 ? rc : -17);
  }

  unsigned created = first;
  const struct item *item = 0;
  while (created < COUNT) {
    item = &items[created];
    if (!item->data) {
      rc = call(MKDIR, PTR(item->path), item->mode, 0);
      if (rc < 0) break;
      ++created;
    } else {
      int fd = call(OPEN, PTR(item->path), CREATE_EXCLUSIVE_RW, item->mode);
      if (fd < 0) { rc = fd; break; }
      ++created; // Roll back even a partial write or failed readback.
      unsigned size = item->data == desc ? describe() : item->size;
      rc = write_and_check(fd, item->data, size);
      int closed = call(CLOSE, fd, 0, 0);
      if (!rc) rc = closed;
      if (rc) break;
    }
  }
  if (rc) {
    const char *left = 0;
    while (created > first) {
      const struct item *p = &items[--created];
      if (call(p->data ? UNLINK : RMDIR, PTR(p->path), 0, 0) && !left) left = p->path;
    }
    report(item->path, rc);
    if (!left) return 1;
    emit(2, "pacman stage rollback incomplete: ");
    emit(2, left);
    return error("\n", 3);
  }
  out("pacman 3.5.4-1 staged in RAMFS\n");
  return 0;
}
