// SPDX-License-Identifier: GPL-3.0-only
// Use the Linux i386 entry stack, XilianOS libc and the shared option parser.
#include "compat.h"
#include <errno.h>
#include <sys/ioctl.h>
#include <sys/stat.h>

static int failed;
static char **environment;

int main(int argc, char **argv) {
  // entry.s passes the original argc/argv, followed by NULL and envp.
  environment = argv + argc + 1;
  int rc = hexd_main(argc, argv);
  if (ferror(stdout)) errx(1, "write failed");
  return failed ? 1 : rc;
}

static void diagnostic(const char *fmt, va_list ap, int system_error) {
  int saved = errno;
  fputs("hexd: ", stderr);
  vfprintf(stderr, fmt, ap);
  if (system_error) fprintf(stderr, ": %s", strerror(saved));
  fputs("\n", stderr);
}

_Noreturn void errx(int status, const char *fmt, ...) {
  va_list ap;
  va_start(ap, fmt);
  diagnostic(fmt, ap, 0);
  va_end(ap);
  exit(status);
}

_Noreturn void err(int status, const char *fmt, ...) {
  va_list ap;
  va_start(ap, fmt);
  diagnostic(fmt, ap, 1);
  va_end(ap);
  exit(status);
}

void warnx(const char *fmt, ...) {
  va_list ap;
  va_start(ap, fmt);
  diagnostic(fmt, ap, 0);
  va_end(ap);
}

void warn(const char *fmt, ...) {
  failed = 1;
  va_list ap;
  va_start(ap, fmt);
  diagnostic(fmt, ap, 1);
  va_end(ap);
}

int isatty(int fd) {
  // Linux TIOCGWINSZ. XilianOS currently returns ENOTTY, leaving -P opt-in.
  unsigned short win[4];
  return ioctl(fd, 0x5413, win) == 0;
}

char *getenv(const char *key) {
  if (strcmp(key, "HEXD_COLORS")) return NULL;
  for (char **p = environment; *p; ++p) {
    if (!strncmp(*p, "HEXD_COLORS=", 12)) {
      char *s = *p + 12;
      if (strlen(s) > 512) {
        warnx("HEXD_COLORS too long");
        return NULL;
      }
      return s;
    }
  }
  return NULL;
}

// Only bounded numeric SGR parameters may be sent to a terminal.
int hexd_sgr(const char *s) {
  for (unsigned i = 0; s[i]; ++i) {
    if (i >= 32 || !(isdigit(s[i]) || s[i] == ';' || s[i] == ':')) return 0;
  }
  return 1;
}

size_t strcspn(const char *s, const char *stop) {
  size_t n = 0;
  while (s[n] && !strchr(stop, s[n])) ++n;
  return n;
}

char *strtok(char *s, const char *delims) {
  static char *cursor;
  if (s) cursor = s;
  char *word;
  do { word = strsep(&cursor, delims); } while (word && !*word);
  return word;
}

int getopt(int argc, char *const *argv, const char *spec) {
  static const struct option none[] = {{0}};
  return getopt_long(argc, argv, spec, none, NULL);
}

// Parse the octal, hexadecimal and decimal offsets supported by hexd.
// They must fit the signed 32-bit off_t on both target systems.
int hexd_number(const char *s, char **end, int base) {
  unsigned n = 0;
  const char *start = s;
  if (!base) {
    base = 10;
    if (s[0] == '0') {
      base = 8;
      if (s[1] == 'x' || s[1] == 'X') {
        base = 16;
        s += 2;
      }
    }
  }
  const char *digits = s;
  for (; *s; ++s) {
    int d;
    if (isdigit(*s)) d = *s - '0';
    else if (*s >= 'a' && *s <= 'f') d = *s - 'a' + 10;
    else if (*s >= 'A' && *s <= 'F') d = *s - 'A' + 10;
    else break;
    if (d >= base) break;
    if (n > (unsigned)(INT32_MAX - d) / base) errx(1, "number too large");
    n = n * base + d;
  }
  *end = (char *)(s == digits ? start : s);
  return (int)n;
}

int hexd_width(const char *s, int columns) {
  char *end;
  int n = hexd_number(s, &end, 10);
  // Upstream allocates two variable-size arrays of 'columns' bytes each.
  if (!*s || *end || (columns && (n < 1 || n > 256)))
    errx(1, columns ? "width must be 1..256" : "invalid group size");
  return n;
}

FILE *hexd_open(const char *path, const char *mode) {
  struct stat st;
  if (stat(path, &st)) return NULL;
  if (!S_ISREG(st.st_mode)) {
    errno = EINVAL;
    return NULL;
  }
  if (st.st_size > INT32_MAX) {
    errno = EOVERFLOW;
    return NULL;
  }
  return fopen(path, mode);
}
