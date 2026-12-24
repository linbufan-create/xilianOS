// SPDX-License-Identifier: GPL-3.0-only
// One foreground console. The XL33 startup clears BSS and supplies the stack.
#include "sd.h"

#define puts_serial tn20_puts
static char note[64];
static uint8_t sector[512];

static int equal(const char *a, const char *b) {
  while (*a && *a == *b) {
    ++a;
    ++b;
  }
  return *a == *b;
}

static void probe(void) {
  int rc = sd_init();
  if (rc) {
    if (rc != 1) sd_release();
    puts_serial("SD unavailable\r\n");
    return;
  }
  if (sd_read_block(0, sector)) {
    puts_serial("SD read failed\r\n");
    return;
  }
  puts_serial("SD LBA0: 512 bytes, CRC OK (read only)\r\n");
}

static int dispatch(char *line) {
  if (!*line) return 0;
  if (equal(line, "help")) {
    puts_serial("help  info  sd  put TEXT  get  halt\r\n");
  } else if (equal(line, "info")) {
    puts_serial("XilianOS 0.1 | Xilian-32 | Tang Nano 20K | 8 MiB SDRAM\r\n");
  } else if (equal(line, "sd")) {
    probe();
  } else if (line[0] == 'p' && line[1] == 'u' && line[2] == 't' && line[3] == ' ') {
    unsigned i = 0;
    while (line[i + 4]) {
      note[i] = line[i + 4];
      ++i;
    }
    note[i] = 0;
    puts_serial("Stored in RAM\r\n");
  } else if (equal(line, "get")) {
    puts_serial(note);
    puts_serial("\r\n");
  } else if (equal(line, "halt")) {
    puts_serial("Returning to ROM\r\n");
    return 1;
  } else {
    puts_serial("Unknown command\r\n");
  }
  return 0;
}

int main(void) {
  char line[sizeof note];
  unsigned n = 0;
  int overflow = 0, cr = 0;
  puts_serial("XilianOS 0.1\r\nType help for commands.\r\nxos> ");
  for (;;) {
    int c = tn20_getc();
    int skip = cr && c == 10;
    cr = c == 13;
    if (skip) continue;
    if (cr || c == 10) {
      puts_serial("\r\n");
      line[n] = 0;
      if (overflow) puts_serial("Line too long\r\n");
      else if (dispatch(line)) return 0;
      n = 0;
      overflow = 0;
      puts_serial("xos> ");
    } else if (!overflow && (c == 8 || c == 127)) {
      if (n) --n;
    } else if (c >= 32 && c <= 126) {
      if (n < sizeof line - 1) line[n++] = (char)c;
      else overflow = 1;
    }
  }
}
