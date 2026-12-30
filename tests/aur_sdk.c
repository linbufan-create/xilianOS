// SPDX-License-Identifier: GPL-3.0-only
// Exercise automatic AUR SDK headers in one program compiled in XilianOS.
// Start with a deeper include chain than the VFS's four open slots.
#include <dirent.h>
#include <ctype.h>
#include <errno.h>
#include <fcntl.h>
#include <inttypes.h>
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <sys/stat.h>
#include <sys/time.h>
#include <unistd.h>

#define CHECK(expr) do { if (!(expr)) { printf("sdk failure %d\n", __LINE__); return 1; } } while (0)

int main(int argc, char **argv, char **envp) {
  CHECK(argc == 2 && !strcmp(argv[1], "sample") && envp == environ);
  CHECK(getenv("LANG") && !strcmp(getenv("LANG"), "C"));
  CHECK(isxdigit('B') && !isxdigit('g') && toupper('a') == 'A');
  intmax_t number = strtoimax("123", NULL, 10);
  CHECK(number == 123);
  time_t epoch = 0;
  struct tm calendar;
  CHECK(gmtime_r(&epoch, &calendar) == &calendar && calendar.tm_year == 70);
  struct stat st;
  CHECK(sizeof(st) == 96 && !stat("/ram/xtcc", &st) && (st.st_mode & 0777) == 0755);
  DIR *dir = opendir("/ram");
  CHECK(dir && readdir(dir) && !closedir(dir));
  FILE *src = fopen("/ram/src/sdk/main.c", "r");
  CHECK(src && fgetc(src) == '/' && ungetc('x', src) == 'x' && fgetc(src) == 'x');
  int copy = dup(fileno(src));
  char bytes[2];
  CHECK(copy >= 3 && pread(copy, bytes, 2, 0) == 2 && !memcmp(bytes, "//", 2));
  CHECK(!close(copy) && !fclose(src));
  int page = getpagesize();
  unsigned char *p = mmap(NULL, page, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANON, -1, 0);
  CHECK(p != MAP_FAILED && !p[0] && page == 4096);
  p[0] = 42;
  p = mremap(p, page, 2 * page, MREMAP_MAYMOVE);
  CHECK(p != MAP_FAILED && p[0] == 42 && !p[page] && !munmap(p, 2 * page));
  CHECK(dup(-1) == -1 && errno == EBADF);
  bool ok = true;
  if (ok) printf("SDK %" PRIdMAX " %02d\n", number, 7);
  return 0;
}
