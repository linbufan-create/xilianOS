// SPDX-License-Identifier: GPL-3.0-only
// Linux i386 option and file wrappers for bgrep 1.0. No argp or gnulib.
#include "compat.h"
#include <fcntl.h>
#include <getopt.h>
#include <sys/stat.h>

struct bgrep_config params;

void error(int status, int errnum, const char *fmt, ...) {
  (void)errnum;
  va_list ap;
  va_start(ap, fmt);
  fputs("bgrep: ", stderr);
  vfprintf(stderr, fmt, ap);
  fputs("\n", stderr);
  va_end(ap);
  if (status) exit(status);
}

void *xmalloc(size_t size) {
  void *p = malloc(size);
  if (!p) error(RESULT_ERROR, 0, "out of memory");
  return p;
}

void *xrealloc(void *ptr, size_t size) {
  if (size > BG_LIMIT) error(RESULT_ERROR, 0, "pattern too long");
  void *p = realloc(ptr, size);
  if (!p) error(RESULT_ERROR, 0, "out of memory");
  return p;
}

void *xmemdup(const void *src, size_t size) {
  return memcpy(xmalloc(size), src, size);
}

size_t strcspn(const char *str, const char *reject) {
  size_t n = 0;
  while (str[n] && !strchr(reject, str[n])) ++n;
  return n;
}

// Parse bounded counts without dd's xstrtoumax dependency. Limit both the
// factors and their product before any multiplication, including repetitions.
unsigned parse_integer(const char *str, strtol_error *invalid) {
  unsigned product = 1;
  *invalid = LONGINT_INVALID;
  for (;;) {
    if (!isdigit(*str)) return 0;
    unsigned n = 0;
    do {
      unsigned digit = *str++ - '0';
      if (n > (INT32_MAX - digit) / 10) return 0;
      n = n * 10 + digit;
    } while (isdigit(*str));
    unsigned scale = 1;
    if (*str && *str != 'x') {
      switch (*str++) {
        case 'c': break;
        case 'w': scale = 2; break;
        case 'b': scale = 512; break;
        case 'k':
        case 'K': scale = (*str == 'B') ? 1000 : 1024; break;
        case 'M': scale = (*str == 'B') ? 1000000 : 1048576; break;
        case 'G': scale = (*str == 'B') ? 1000000000 : 1073741824; break;
        default: return 0;
      }
      if (scale >= 1000 && *str == 'B') ++str;
    }
    if (n > INT32_MAX / scale) return 0;
    n *= scale;
    if (n && product > INT32_MAX / n) return 0;
    product *= n;
    if (!*str) break;
    if (*str++ != 'x') return 0;
  }
  *invalid = LONGINT_OK;
  return product;
}

static int search_input(const char *path) {
  if (!strcmp(path, "-")) return searchfile("stdin", STDIN_FILENO, params.pattern);
  struct stat st;
  if (stat(path, &st) || !S_ISREG(st.st_mode)) {
    error(0, 0, "%s: regular file required", path);
    return RESULT_ERROR;
  }
  int fd = open(path, O_RDONLY);
  if (fd < 0) {
    error(0, 0, "%s: cannot open", path);
    return RESULT_ERROR;
  }
  int result = searchfile(path, fd, params.pattern);
  close(fd);
  return result;
}

int main(int argc, char **argv) {
  static const struct option longopts[] = {
    {"first-only", no_argument, NULL, 'F'},
    {"with-filename", no_argument, NULL, 'H'},
    {"byte-offset", no_argument, NULL, 'b'},
    {"count", no_argument, NULL, 'c'},
    {"files-with-matches", no_argument, NULL, 'l'},
    {"quiet", no_argument, NULL, 'q'},
    {"skip", required_argument, NULL, 's'},
    {"after-context", required_argument, NULL, 'A'},
    {"before-context", required_argument, NULL, 'B'},
    {"context", required_argument, NULL, 'C'},
    {"hex-pattern", required_argument, NULL, 'x'},
    {"version", no_argument, NULL, 'V'},
    {"help", no_argument, NULL, 'h'},
    {0}
  };
  const char *pattern = NULL;
  for (;;) {
    int key = getopt_long(argc, argv, "FHbclqs:A:B:C:x:Vh", longopts, NULL);
    if (key == -1) break;
    switch (key) {
      case 'F': params.first_only = 1; break;
      case 'H': params.print_filenames = 1; break;
      case 'b': params.print_mode = MAX(params.print_mode, OFFSETS); break;
      case 'c': params.print_mode = MAX(params.print_mode, COUNT_MATCHES); break;
      case 'l':
        params.print_mode = MAX(params.print_mode, LIST_FILENAMES);
        params.first_only = 1;
        break;
      case 'q': params.print_mode = QUIET; params.first_only = 1; break;
      case 's':
      case 'A':
      case 'B':
      case 'C': {
        strtol_error invalid;
        unsigned count = parse_integer(optarg, &invalid);
        if (invalid || (key != 's' && count > BG_LIMIT))
          error(RESULT_ERROR, 0, "invalid byte count");
        if (key == 's') params.skip_to = (off_t)count;
        if (key == 'A' || key == 'C') params.bytes_after = count;
        if (key == 'B' || key == 'C') params.bytes_before = count;
        break;
      }
      case 'x':
        if (pattern) error(RESULT_ERROR, 0, "duplicate pattern");
        pattern = optarg;
        break;
      case 'V': puts("bgrep 1.0"); return 0;
      case 'h':
        puts("Usage: bgrep [-FHbclq] [-s bytes] [-A|-B|-C bytes] [-x] PATTERN [FILE ...]\n"
             "Hex pairs, quoted text, wildcards (?\?), groups and repeats.\n"
             "4096-byte patterns and context. After-context requires seekable input.");
        return 0;
      default: return RESULT_ERROR;
    }
  }
  if (!pattern && optind < argc) pattern = argv[optind++];
  if (!pattern) error(RESULT_ERROR, 0, "expected pattern");
  params.pattern = byte_pattern_from_string(pattern);
  if (!params.pattern) return RESULT_ERROR;
  int result = RESULT_NO_MATCH;
  if (optind == argc) result = search_input("-");
  for (; optind < argc; ++optind) {
    int status = search_input(argv[optind]);
    if (result == RESULT_NO_MATCH || status == RESULT_ERROR) result = status;
  }
  byte_pattern_free(params.pattern);
  if (ferror(stdout)) error(RESULT_ERROR, 0, "write failed");
  return result;
}
