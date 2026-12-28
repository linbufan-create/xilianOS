// SPDX-License-Identifier: GPL-3.0-only
// Preserve the original stdin filter. A leading -f gives UART guests a
// finite input source without requiring a shell pipe or an interactive EOF.
#include "compat.h"
#include "internal.h"
#include <string.h>
#include <sys/stat.h>

static FILE *input;
int optind = 1, optopt;
char *optarg;

// Short options only. Upstream uses a leading colon for quiet errors.
int getopt(int argc, char *const *argv, const char *spec) {
  static const char *next;
  optarg = NULL;
  if (!next || !*next) {
    if (optind == argc || argv[optind][0] != '-' || !argv[optind][1]) return -1;
    next = argv[optind++] + 1;
    if (!strcmp(next, "-")) return -1;
  }
  optopt = (unsigned char)*next++;
  const char *p = strchr(spec, optopt);
  if (!p || optopt == ':') return '?';
  if (p[1] == ':') {
    if (*next) optarg = (char *)next;
    else if (optind < argc) optarg = argv[optind++];
    else return ':';
    next = NULL;
  }
  return optopt;
}

int url_getchar(void) {
  return ferror(stdout) ? EOF : fgetc(input);
}

// Unlike scanf("%2s"), never skip whitespace after '%'. Avoid printing
// control characters in the upstream invalid-escape diagnostic.
int url_pair(char *s) {
  for (unsigned i = 0; i < 2; ++i) {
    int c = url_getchar();
    if (c == EOF) return 0;
    s[i] = isprint(c) ? (char)c : '?';
    if (!isxdigit(c)) return 0;
  }
  return 1;
}

static unsigned digit(int c) {
  return c <= '9' ? c - '0' : (c | 32) - 'a' + 10;
}

unsigned url_byte(const char *s) {
  return digit(s[0]) * 16 + digit(s[1]);
}

int main(int argc, char **argv) {
  input = stdin;
  if (argc > 1 && !strcmp(argv[1], "-f")) {
    struct stat st;
    if (argc < 3 || stat(argv[2], &st) || !S_ISREG(st.st_mode) ||
        !(input = fopen(argv[2], "rb")) || fstat(input->fd, &st) || !S_ISREG(st.st_mode)) {
      fputs("urlencode: cannot open regular file\n", stderr);
      return 1;
    }
    argc -= 2;
    argv += 2;
  }
  int status = url_main(argc, argv);
  int failed = ferror(input);
  if (input != stdin && fclose(input)) failed = 1;
  if (failed || ferror(stdout)) {
    fputs(failed ? "urlencode: read failed\n" : "urlencode: write failed\n", stderr);
    return 1;
  }
  return status;
}
