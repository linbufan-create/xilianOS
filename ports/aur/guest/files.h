// SPDX-License-Identifier: GPL-3.0-only
// Single volatile work area. Never truncate or unlink somebody else's inbox.
#pragma once
#include <fcntl.h>
#include <stdio.h>
#include <string.h>
#include <unistd.h>

#define SOURCE "/ram/xsrcinfo"
#define PAYLOAD "/ram/xprogram"
#define INBOX "/ram/local.pkg.tar"

// VFS can return just 4096 bytes before EOF. Require one complete, bounded file.
static inline int load_file(const char *path, void *data, unsigned capacity) {
  int fd = open(path, O_RDONLY);
  if (fd < 0) return -1;
  unsigned used = 0;
  int n = 0;
  while (used < capacity) {
    n = read(fd, (unsigned char *)data + used, capacity - used);
    if (n <= 0) break;
    used += n;
  }
  unsigned char extra;
  if (used == capacity) n = read(fd, &extra, 1);
  return !close(fd) && !n && used ? (int)used : -1;
}

static inline int create_verified(const char *path, const unsigned char *data, unsigned n) {
  int fd = open(path, O_CREAT | O_EXCL | O_RDWR, 0644u);
  if (fd < 0) return 0;
  int ok = write(fd, data, n) == (int)n && lseek(fd, 0, SEEK_SET) == 0;
  unsigned char block[512];
  while (ok && n) {
    unsigned piece = n < sizeof block ? n : sizeof block;
    ok = read(fd, block, piece) == (int)piece && !memcmp(block, data, piece);
    n -= piece;
    data += piece;
  }
  ok = ok && read(fd, block, 1) == 0;
  if (close(fd) == 0 && ok) return 1;
  if (unlink(path)) printf("Check incomplete file %s\n", path);
  return 0;
}
