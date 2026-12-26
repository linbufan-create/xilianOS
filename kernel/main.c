// SPDX-License-Identifier: GPL-3.0-only
// One foreground console. The XL33 startup clears BSS and supplies the stack.
#include "tn20.h"
#include "fs.h"
#include "app.h"

#define puts_serial tn20_puts
static char note[64];


static int equal(const char *a, const char *b) {
  while (*a && *a == *b) {
    ++a;
    ++b;
  }
  return *a == *b;
}

static int dispatch(char *line) {
  if (!*line) return 0;
  if (equal(line, "help")) {
    puts_serial("help  info  sd  ls [PATH]  cat PATH  run PATH [ARGS]  linux PATH [ARGS]  put TEXT  get  halt\r\nmounts  mkdir PATH  rmdir PATH  rm PATH  write PATH TEXT  append PATH TEXT  cp SRC DST  save /ram/SRC NAME.EXT\r\n");
  } else if (equal(line, "info")) {
    puts_serial("XilianOS 0.3-dev | Xilian-32 | Tang Nano 20K | 8 MiB SDRAM\r\n");
  } else if (equal(line, "run") || (line[0] == 'r' && line[1] == 'u' &&
                                   line[2] == 'n' && line[3] == ' ')) {
    run_app(line + 3, 0);
  } else if (equal(line, "linux") || (line[0] == 'l' && line[1] == 'i' && line[2] == 'n' &&
                                    line[3] == 'u' && line[4] == 'x' && line[5] == ' ')) {
    run_app(line + 5, 1);
  } else if (equal(line, "sd")) {
    fs_command(PROBE, "");
  } else if (equal(line, "ls") || (line[0] == 'l' && line[1] == 's' && line[2] == ' ')) {
    fs_command(LIST, line[2] ? line + 3 : "");
  } else if (equal(line, "cat") || (line[0] == 'c' && line[1] == 'a' &&
                                   line[2] == 't' && line[3] == ' ')) {
    fs_command(SHOW, line[3] ? line + 4 : "");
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
  } else if (!fs_shell(line)) {
    puts_serial("Unknown command\r\n");
  }
  return 0;
}

int main(void) {
  char line[sizeof note];
  unsigned n = 0;
  int overflow = 0, cr = 0;
  puts_serial("XilianOS 0.3-dev\r\nType help for commands.\r\n\036xos> ");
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
      puts_serial("\036xos> ");
    } else if (!overflow && (c == 8 || c == 127)) {
      if (n) --n;
    } else if (c >= 32 && c <= 126) {
      if (n < sizeof line - 1) line[n++] = (char)c;
      else overflow = 1;
    }
  }
}
