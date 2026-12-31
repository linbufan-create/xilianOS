// SPDX-License-Identifier: GPL-3.0-only
// Idle full-kernel shell only. Neither operation launches a restored program.
#include "xenv.h"
#include "console.h"
#include "elf32.h"
#include "fs.h"
static int prefix(const char *s, const char *command) {
  while (*command) if (*s++ != *command++) return 0;
  return 1;
}

void xenv_command(const char *args) {
  static char path[] = "/sd/XAUR0000.ENV";
  int save = prefix(args, "save ");
  if (!save && !prefix(args, "load ")) goto usage;
  for (unsigned i = 0; i < 4; ++i) {
    char c = args[i + 5];
    if (c < '0' || c > '9') goto usage;
    path[8+i] = c;
  }
  if (args[9]) goto usage;
  int rc;
  if (save) {
    uint8_t *data = (uint8_t *)APP_BASE;
    rc = xenv_encode(data);
    if (rc > 0) rc = fs_publish_env(path + 4, data, rc);
  } else {
    const uint8_t *data;
    unsigned size;
    if (!fs_read_image(path, &data, &size)) return;
    rc = xenv_decode(data, size);
  }
  if (!rc) {
    con_puts(save ? "Saved " : "Loaded ");
    con_puts(path);
    con_puts("\r\n");
  } else if (rc == -84) con_puts("SD commit uncertain. Check card before retry\r\n");
  else if (rc == -17) con_puts(save ? "Slot occupied\r\n" : "RAM target occupied\r\n");
  else if (rc == -28) con_puts("No space left\r\n");
  else if (rc == -22) con_puts(save ? "Incomplete environment\r\n" : "Invalid environment\r\n");
  else con_puts("Environment I/O failed\r\n");
  return;
usage:
  con_puts("xenv save NNNN | xenv load NNNN\r\n");
}
