// SPDX-License-Identifier: GPL-3.0-only
// Explicit-date front end to the pinned public-domain upstream source.
// Only the verified, adapted copy in the private build directory is used.
#include <ddate.c>

static int number(const char *s) {
  int value = 0;
  while (*s) {
    if (*s < '0' || *s > '9') return 0;
    value = value * 10 + (*s++ - '0');
    if (value > 9999) return 0;
  }
  return value;
}

// Each pair of format bytes emits at most 14 bytes. A 48-byte format
// therefore fits the original 391-byte buffer. A single explicit leap-day
// span must enclose all weekday and day fields, which have no leap-day index.
static int valid_format(const char *s) {
  if (strlen(s) > 48) return 0;
  int span = 0, implicit = 0;
  for (; *s; ++s) {
    if (*s != '%') continue;
    if (!*++s || !strchr("AaBbdeHNntYX{}", *s)) return 0;
    if (*s == '{') {
      if (span || implicit) return 0;
      span = 1;
    } else if (*s == '}') {
      if (span != 1) return 0;
      span = 2;
    } else if (strchr("Aade", *s)) {
      if (span == 2) return 0;
      if (!span) implicit = 1;
    }
  }
  return span != 1;
}

int main(int argc, char **argv) {
  const char *fmt = default_fmt;
  int first = 1;
  if (argc > 1 && *argv[1] == '+') {
    fmt = argv[1]+1;
    ++first;
  }
  if (argc != first+3 || !valid_format(fmt)) {
    fputs("usage: ddate [+format] day month year\n", stderr);
    return 1;
  }
  struct disc_time date = makeday(number(argv[first+1]), number(argv[first]), number(argv[first+2]));
  if (date.season == -1) {
    puts("Invalid date -- out of range");
    return -1;
  }
  char output[23*17];
  format(output, fmt, date);
  return puts(output) < 0 ? 1 : 0;
}
