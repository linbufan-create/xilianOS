// SPDX-License-Identifier: GPL-3.0-only
// One foreground console. The XL33 startup clears BSS and supplies the stack.
#include "console.h"
#include "video.h"
#include "tn20.h"
#include "fs.h"
#include "app.h"
#include "ui/ui.h"
#if !defined(XOS_PC) && !defined(XOS_NO_WIFI)
#include "wifi.h"
#endif

#ifdef XOS_ENV
#include "xenv.h"
#endif

static char note[UI_NOTE];

static int equal(const char *a, const char *b) {
  while (*a && *a == *b) {
    ++a;
    ++b;
  }
  return *a == *b;
}

static int dispatch(char *line) {
  if (!*line || ui_command(line, note)) return 0;
  if (equal(line, "help")) {
#ifdef XOS_PC
    con_puts("help  info  ls [PATH]  cat PATH  run PATH [ARGS]  linux PATH [ARGS]  put TEXT  get  halt\r\npwd  cd [PATH|-]  mounts  mkdir PATH  rmdir PATH  rm PATH  write PATH TEXT  append PATH TEXT  cp SRC DST\r\n");
#else
    con_puts("help  info  sd  sdboot  ls [PATH]  cat PATH  run PATH [ARGS]  linux PATH [ARGS]  put TEXT  get  halt\r\npwd  cd [PATH|-]  mounts  mkdir PATH  rmdir PATH  rm PATH  write PATH TEXT  append PATH TEXT  cp SRC DST  save /ram/SRC NAME.EXT\r\nscreen info|test|demo|dump  clear  cursor X Y  color FG BG\r\nfb demo|show|text|test|dump  run :fb  linux :fb\r\n");
#endif
    ui_help();
    pkg_help();
#ifdef XOS_ENV
    con_puts("xenv save NNNN | xenv load NNNN\r\n");
#endif
#if !defined(XOS_PC) && !defined(XOS_NO_WIFI)
    con_puts(WIFI_USAGE);
  } else if (equal(line, "wifi") || (line[0] == 'w' && line[1] == 'i' &&
             line[2] == 'f' && line[3] == 'i' && line[4] == ' ')) {
    wifi_command(line + (line[4] ? 5 : 4));
#endif
#ifdef XOS_ENV
  } else if (line[0] == 'x' && line[1] == 'e' && line[2] == 'n' && line[3] == 'v' &&
             (!line[4] || line[4] == ' ')) {
    xenv_command(line + (line[4] ? 5 : 4));
#endif
  } else if (equal(line, "info")) {
#ifdef XOS_PC
    con_puts("XilianOS 0.3-dev | i386 PC | Multiboot v1 | COM1 115200\r\n");
#else
    con_puts("XilianOS 0.3-dev | Xilian-32 | Tang Nano 20K | 8 MiB SDRAM\r\n");
#endif
  } else if (equal(line, "run") || (line[0] == 'r' && line[1] == 'u' &&
                                   line[2] == 'n' && line[3] == ' ')) {
    run_app(line + 3, 0, 0);
  } else if (equal(line, "linux") || (line[0] == 'l' && line[1] == 'i' && line[2] == 'n' &&
                                    line[3] == 'u' && line[4] == 'x' && line[5] == ' ')) {
    run_app(line + 5, 1, 0);
  } else if (equal(line, "sdboot")) {
    fs_sdboot();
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
    con_puts("Stored in RAM\r\n");
  } else if (equal(line, "get")) {
    con_puts(note);
    con_puts("\r\n");
  } else if (equal(line, "halt")) {
#ifdef XOS_PC
    con_puts("CPU halted\r\n");
#else
    con_puts("Returning to ROM\r\n");
#endif
    return 1;
  } else if (!screen_command(line) && !fs_shell(line) && !pkg_shell(line)) {
    con_puts("Unknown command\r\n");
  }
  return 0;
}

int main(void) {
  char line[sizeof note];
  unsigned n = 0;
  int overflow = 0, cr = 0;
  console_init();
  ui_boot(note);
#ifdef XOS_ENV
  con_puts("XilianOS 0.3-dev\r\nType help for commands.\r\n");
  if (XOS_ENV[0]) xenv_command("load " XOS_ENV);
  con_puts("\036xos> ");
#else
  con_puts("XilianOS 0.3-dev\r\nType help for commands.\r\n\036xos> ");
#endif
  for (;;) {
    int c = tn20_getc();
    int skip = cr && c == 10;
    cr = c == 13;
    if (skip) continue;
    if (cr || c == 10) {
      con_puts("\r\n");
      line[n] = 0;
      if (overflow) con_puts("Line too long\r\n");
      else if (dispatch(line)) { video_shutdown(); return 0; }
      n = 0;
      overflow = 0;
      con_puts("\036xos> ");
    } else if (!overflow && (c == 8 || c == 127)) {
      if (n) {
        --n;
#ifdef XOS_PC
        tn20_puts("\b \b");
#else
        if (!ui_active()) screen_puts("\b \b");
#endif
      }
    } else if (c >= 32 && c <= 126) {
      if (n < sizeof line - 1) {
        line[n++] = (char)c;
#ifdef XOS_PC
        // QEMU's raw COM1 terminal does not echo the command for us.
        tn20_putc(c);
#else
        if (!ui_active()) screen_putc(c);
#endif
      }
      else overflow = 1;
    }
  }
}
