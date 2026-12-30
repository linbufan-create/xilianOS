// SPDX-License-Identifier: GPL-3.0-only
// Bootstrap an offline SDK in volatile storage. Never replace existing files.
#include <sys/stat.h>
#include "../guest/files.h"

struct item { const char *name; const unsigned char *data; unsigned size; };
#include "sdk.h"

int main(void) {
  if (mkdir("/ram/inc", 0755)) {
    puts("Cannot create /ram/inc");
    return 1;
  }
  for (unsigned i = 0; i < sizeof sdk / sizeof *sdk; ++i) {
    if (create_verified(sdk[i].name, sdk[i].data, sdk[i].size)) continue;
    printf("Cannot create %s\n", sdk[i].name);
    while (i) if (unlink(sdk[--i].name)) puts("Check SDK files");
    if (rmdir("/ram/inc")) puts("Check /ram/inc");
    return 1;
  }
  puts("TinyCC SDK ready");
  return 0;
}
