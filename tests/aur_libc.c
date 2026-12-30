// SPDX-License-Identifier: GPL-3.0-only
// C locale, i386 numeric limits, short-option state, environment and streams.
#include <errno.h>
#include <inttypes.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
#include <sys/time.h>
#include <time.h>

#define CHECK(expr) do { if (!(expr)) return __LINE__; } while (0)

int main(int argc, char **argv, char **envp) {
  CHECK(environ == envp && getenv("LANG") && !strcmp(getenv("LANG"), "C"));
  CHECK(!getenv("") && !getenv("LANG=") && !getenv("LAN"));
  CHECK(getopt(argc, argv, "ab:") == 'a');
  CHECK(getopt(argc, argv, "ab:") == 'b' && !strcmp(optarg, "13"));
  CHECK(getopt(argc, argv, "ab:") == -1 && optind == 3);
  char *options[] = {"test", "-ab", "value", "-b", NULL};
  optind = 0;
  CHECK(getopt(4, options, ":ab:") == 'a');
  CHECK(getopt(4, options, ":ab:") == 'b' && !strcmp(optarg, "value"));
  CHECK(getopt(4, options, ":ab:") == ':' && !optarg && optopt == 'b');
  CHECK(getopt(4, options, ":ab:") == -1);

  char *end;
  errno = 0;
  CHECK(atoi("-10") == -10 && atol(" +42") == 42);
  CHECK(strtol(" -0xaA!", &end, 0) == -170 && *end == '!');
  CHECK(strtol("0x", &end, 0) == 0 && *end == 'x');
  CHECK(strtol("0778", &end, 0) == 63 && *end == '8');
  CHECK(strtol(" +", &end, 10) == 0 && *end == ' ');
  CHECK(strtol("Zz", &end, 36) == 1295 && !*end);
  CHECK(strtol("-2147483648", NULL, 10) == INT32_MIN && !errno);
  CHECK(strtoul("-1", NULL, 10) == UINT32_MAX && !errno);
  CHECK(strtoimax("-9223372036854775808", NULL, 10) == INTMAX_MIN && !errno);
  CHECK(strtoumax("18446744073709551615", NULL, 10) == UINTMAX_MAX && !errno);
  CHECK(strtol("12", &end, 37) == 0 && errno == EINVAL && *end == '1');
  errno = 0;
  CHECK(strtol("21474836480z", &end, 10) == INT32_MAX && errno == ERANGE && *end == 'z');
  errno = 0;
  CHECK(strtol("-2147483649", &end, 10) == INT32_MIN && errno == ERANGE);
  errno = 0;
  CHECK(strtoul("-4294967296", &end, 10) == UINT32_MAX && errno == ERANGE);
  errno = 0;
  CHECK(strtoimax("9223372036854775808", &end, 10) == INTMAX_MAX && errno == ERANGE);
  errno = 0;
  CHECK(strtoumax("18446744073709551616", &end, 10) == UINTMAX_MAX && errno == ERANGE);

  char buf[16] = ",,a,";
  strcat(buf, "bc");
  strncat(buf, ":xyz", 2);
  CHECK(!strcmp(buf, ",,a,bc:x") && strnlen(buf, 4) == 4);
  CHECK(strspn(buf, ",") == 2 && strcspn(buf, "x:") == 6);
  CHECK(strpbrk(buf, "xc") == buf + 5 && memchr(buf, 'x', 7) == NULL);
  CHECK(!strcmp(strtok(buf, ","), "a"));
  CHECK(!strcmp(strtok(NULL, ",:"), "bc"));
  CHECK(!strcmp(strtok(NULL, ","), "x") && !strtok(NULL, ","));
  CHECK(fileno(stdout) == 1 && fileno(stderr) == 2 && !isatty(-1));
  CHECK(argc == 5);
  CHECK(freopen(argv[3], "rb", stdin) == stdin && fileno(stdin) == 0);
  CHECK(getchar() == 'X' && ungetc('a', stdin) == 'a');
  CHECK(ftell(stdin) == 0 && ungetc('b', stdin) == EOF && getc(stdin) == 'a');
  CHECK(fgetc(stdin) == 'O' && ungetc('p', stdin) == 'p');
  CHECK(fread(buf, 0, 1, stdin) == 0);
  CHECK(fread(buf, 3, 1, stdin) == 1 && !memcmp(buf, "pS!", 3));
  CHECK(getc(stdin) == EOF && feof(stdin));
  CHECK(ungetc(EOF, stdin) == EOF && feof(stdin));
  CHECK(ungetc(255, stdin) == 255 && !feof(stdin) && getchar() == 255);
  CHECK(getc(stdin) == EOF && ungetc('z', stdin) == 'z');
  CHECK(fgets(buf, sizeof buf, stdin) == buf && !strcmp(buf, "z"));
  rewind(stdin);
  CHECK(getc(stdin) == 'X' && ungetc('r', stdin) == 'r');
  CHECK(fgets(buf, 3, stdin) == buf && !strcmp(buf, "rO"));
  CHECK(ungetc('t', stdin) == 't' && fseek(stdin, 0, SEEK_CUR) == 0);
  CHECK(getc(stdin) == 'O' && ungetc('u', stdin) == 'u');
  CHECK(freopen(argv[3], "r", stdin) == stdin && getchar() == 'X');

  CHECK(freopen(argv[4], "r", stdin) == stdin);
  strcpy(buf, "keep");
  CHECK(scanf("%s", buf) == EOF && errno == EINVAL && !strcmp(buf, "keep"));
  CHECK(scanf("%3s", buf) == 1 && !strcmp(buf, "X") && getchar() == ' ');
  memset(buf, '*', sizeof buf);
  unsigned value;
  int n;
  CHECK(scanf("%2s", buf) == 1 && !strcmp(buf, "4f") && buf[3] == '*');
  CHECK(sscanf(buf, "%x", &value) == 1 && value == 79 && getchar() == 'T');
  CHECK(scanf("%2s", buf) == 1 && !strcmp(buf, "21"));
  CHECK(sscanf(buf, "%X", &value) == 1 && value == 33);
  CHECK(scanf("%2s", buf) == 1 && !strcmp(buf, "z") && feof(stdin));
  CHECK(scanf("%2s", buf) == EOF && !strcmp(buf, "z"));
  CHECK(sscanf(buf, "%x", &value) == 0 && value == 33);
  CHECK(sscanf(" \t", "%u", &value) == EOF && value == 33);
  CHECK(sscanf(" -14tail", "%d", &n) == 1 && n == -14);
  CHECK(sscanf("0xFF", "%i", &n) == 1 && n == 255);
  CHECK(sscanf("4294967295", "%u", &value) == 1 && value == UINT32_MAX);
  CHECK(sscanf("77", "%o", &value) == 1 && value == 63);
  CHECK(sscanf("1 2", "%u %d", &value, &n) == EOF && errno == EINVAL && value == 63);
  CHECK(sscanf("4294967296", "%u", &value) == 0 && errno == ERANGE && value == 63);
  CHECK(printf("%08lx %jd %ju %zu %hhd %%\n", 0x1234UL, INTMAX_MIN, UINTMAX_MAX,
               (size_t)4, -7) == 58);
  struct tm parts;
  time_t stamp = INT32_MIN;
  CHECK(gmtime_r(&stamp, &parts) == &parts && parts.tm_year == 1 && parts.tm_mon == 11);
  CHECK(parts.tm_mday == 13 && parts.tm_wday == 5 && parts.tm_yday == 346);
  CHECK(parts.tm_hour == 20 && parts.tm_min == 45 && parts.tm_sec == 52);
  stamp = -1;
  CHECK(localtime_r(&stamp, &parts) == &parts && parts.tm_year == 69 && parts.tm_mon == 11);
  CHECK(parts.tm_mday == 31 && parts.tm_hour == 23 && parts.tm_min == 59 && parts.tm_sec == 59);
  stamp = 0;
  CHECK(gmtime(&stamp)->tm_wday == 4 && !localtime(&stamp)->tm_isdst);
  stamp = 951782400;
  CHECK(gmtime_r(&stamp, &parts) == &parts && parts.tm_year == 100 && parts.tm_mon == 1);
  CHECK(parts.tm_mday == 29 && parts.tm_yday == 59 && parts.tm_wday == 2);
  stamp = INT32_MAX;
  CHECK(gmtime_r(&stamp, &parts) == &parts && parts.tm_year == 138 && parts.tm_mon == 0);
  CHECK(parts.tm_mday == 19 && parts.tm_hour == 3 && parts.tm_min == 14 && parts.tm_sec == 7);
  srandom(123);
  long sample = random();
  CHECK(sample >= 0 && random() != sample);
  srandom(123);
  CHECK(random() == sample);
  char shortbuf[5];
  CHECK(sprintf(shortbuf, "%d", 12345) == 5 && !strcmp(shortbuf, "1234"));

  struct timeval tv = {11, 22};
  struct timespec tp = {33, 44};
  time_t out = 55;
  errno = 0;
  if (!strcmp(argv[3], "/ram/probe")) {
    // The Tang image has no RTC. Never report the epoch as a real clock.
    CHECK(time(NULL) == -1 && errno == ENOSYS);
    errno = 0;
    CHECK(time(&out) == -1 && errno == ENOSYS && out == 55);
    errno = 0;
    CHECK(gettimeofday(&tv, NULL) == -1 && errno == ENOSYS && tv.tv_sec == 11 && tv.tv_usec == 22);
    errno = 0;
    CHECK(clock_gettime(CLOCK_REALTIME, &tp) == -1 && errno == ENOSYS);
    CHECK(tp.tv_sec == 33 && tp.tv_nsec == 44);
  } else {
    CHECK(time(NULL) > 0);
    stamp = time(&out);
    CHECK(stamp == out && out > 55);
    CHECK(gettimeofday(&tv, NULL) == 0 && tv.tv_sec > 0 && (unsigned)tv.tv_usec < 1000000);
    CHECK(clock_gettime(CLOCK_REALTIME, &tp) == 0 && tp.tv_sec > 0 &&
          (unsigned)tp.tv_nsec < 1000000000);
  }
  return 0;
}
