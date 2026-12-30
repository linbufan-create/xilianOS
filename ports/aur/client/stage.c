// SPDX-License-Identifier: GPL-3.0-only
// Create xaur plus optional source snapshots without overwriting RAMFS.
#include <errno.h>
#include "syscall.h"
#include <sys/stat.h>
#include "repo.h"
#include "../guest/files.h"

struct entry { const char *path; const unsigned char *data; unsigned size; };
#include "entries.h"

int main(void) {
  int made = !mkdir(REPO, 0755);
  struct stat st;
  if (!made && (errno != EEXIST || stat(REPO, &st) || !S_ISDIR(st.st_mode))) {
    puts("Repository unavailable");
    return 1;
  }
  for (unsigned i = 0; i < sizeof entries / sizeof *entries; ++i) {
    const struct entry *item = entries + i;
    if (item->data ? create_verified(item->path, item->data, item->size) : !mkdir(item->path, 0755)) {
      if (i || !xos_call(NULL, 15, (uintptr_t)item->path, 0755, 0)) continue;
      if (unlink(item->path)) printf("Check incomplete path: %s\n", item->path);
    }
    printf("Cannot stage: %s\n", item->path);
    while (i) {
      item = entries + --i;
      if (item->data ? unlink(item->path) : rmdir(item->path))
        printf("Check incomplete path: %s\n", item->path);
    }
    if (made && rmdir(REPO)) puts("Check " REPO);
    return 1;
  }
  puts("Staged /ram/xaur and " REPO);
  return 0;
}
