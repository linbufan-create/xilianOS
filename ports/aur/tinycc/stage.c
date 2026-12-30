// SPDX-License-Identifier: GPL-3.0-only
// Bootstrap an offline SDK in volatile storage. Never replace existing files.
#include <sys/stat.h>
#include "syscall.h"
#include "../guest/files.h"

struct item { const char *name; const unsigned char *data; unsigned size; };
#include "sdk.h"

int main(void) {
  unsigned made = 0;
  while (made < sizeof sdk / sizeof *sdk) {
    const struct item *item = sdk + made;
    if (!create_verified(item->name, item->data, item->size)) {
      printf("Cannot create %s\n", item->name);
      goto fail;
    }
    ++made;
    if (!strcmp(item->name, "/ram/xtcc")) {
      enum { SYS_CHMOD = 15 };
      struct stat st;
      if (xos_call(NULL, SYS_CHMOD, (uintptr_t)item->name, 0755, 0) ||
          stat(item->name, &st) || (st.st_mode & 0777) != 0755) {
        puts("Cannot mark /ram/xtcc executable");
        goto fail;
      }
    }
  }
  puts("TinyCC SDK ready");
  return 0;
fail:
  while (made) if (unlink(sdk[--made].name)) puts("Check SDK files");
  return 1;
}
