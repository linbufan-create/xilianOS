// SPDX-License-Identifier: GPL-3.0-only
// Additional C/POSIX functions for static i386 AUR guests only.
#define AUR_STREAM_IMPL
#include <ctype.h>
#include <err.h>
#include <errno.h>
#include <inttypes.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/time.h>
#include "internal.h"

char **environ;
static const char *program;
extern int __real_main(int, char **, char **);

int __wrap_main(int argc, char **argv) {
  environ = argv + argc + 1;
  program = argc ? argv[0] : "";
  const char *slash = strrchr(program, '/');
  if (slash) program = slash + 1;
  return __real_main(argc, argv, environ);
}

char *getenv(const char *key) {
  size_t n = strlen(key);
  if (!n || strchr(key, '=')) return NULL;
  for (char **p = environ; p && *p; ++p)
    if (!strncmp(*p, key, n) && (*p)[n] == '=') return *p + n + 1;
  return NULL;
}

int isatty(int fd) {
  // Linux i386 TCGETS. A plain UART without termios is not a terminal.
  unsigned termios[16];
  return ioctl(fd, 0x5401, termios) == 0;
}

// Each compact guest has 32 descriptors and this runtime has one FILE
// per descriptor. A zero slot is empty. Byte 0xff is stored as 256.
enum { FD_COUNT = 32 };
static unsigned short pending[FD_COUNT];

static int pushed(FILE *f) {
  return (unsigned)f->fd < FD_COUNT && pending[f->fd];
}
static void discard(FILE *f) {
  if ((unsigned)f->fd < FD_COUNT) pending[f->fd] = 0;
}

int fileno(FILE *f) { return f->fd; }
int aur_fclose(FILE *f) {
  discard(f);
  return fclose(f);
}

FILE *freopen(const char *path, const char *mode, FILE *stream) {
  // All writes are synchronous. Preserve the original descriptor number
  // even when an earlier descriptor is available to fopen.
  int fd = stream->fd;
  if (stream == stdin) fd = 0;
  if (stream == stdout) fd = 1;
  if (stream == stderr) fd = 2;
  discard(stream);
  if (stream->fd >= 0) close(stream->fd);
  stream->fd = -1;
  clearerr(stream);
  FILE *other = NULL;
  if (path) other = fopen(path, mode);
  else errno = EINVAL;
  if (other) {
    if (other->fd == fd) free(other);
    else {
      int rc = xos_call(xlc_api, 63, other->fd, fd, 0); // i386 dup2
      fclose(other);
      if (rc < 0) {
        errno = -rc;
        goto fail;
      }
    }
    stream->fd = fd;
    return stream;
  }
fail:
  if (stream != stdin && stream != stdout && stream != stderr) free(stream);
  return NULL;
}

int ungetc(int c, FILE *f) {
  if (c == EOF || (unsigned)f->fd >= FD_COUNT || pushed(f)) return EOF;
  pending[f->fd] = (unsigned char)c + 1;
  f->eof = 0;
  return (unsigned char)c;
}

size_t aur_fread(void *buf, size_t size, size_t n, FILE *f) {
  if (!pushed(f) || !size || !n || size > SIZE_MAX / n) return fread(buf, size, n, f);
  unsigned char *bytes = buf;
  bytes[0] = pending[f->fd] - 1;
  discard(f);
  return (1 + fread(bytes + 1, 1, size * n - 1, f)) / size;
}

int aur_fgetc(FILE *f) {
  unsigned char byte;
  return aur_fread(&byte, 1, 1, f) == 1 ? byte : EOF;
}
int aur_getchar(void) { return aur_fgetc(stdin); }
int getc(FILE *f) { return aur_fgetc(f); }

char *aur_fgets(char *buf, int n, FILE *f) {
  if (n < 2 || !pushed(f)) return fgets(buf, n, f);
  buf[0] = (char)aur_fgetc(f);
  buf[1] = 0;
  if (buf[0] != '\n' && !fgets(buf + 1, n - 1, f) && ferror(f)) return NULL;
  return buf;
}

int aur_fseek(FILE *f, long offset, int whence) {
  if (whence == SEEK_CUR && pushed(f)) {
    if (offset == INT32_MIN) {
      errno = EOVERFLOW;
      return -1;
    }
    --offset;
  }
  if (fseek(f, offset, whence)) return -1;
  discard(f);
  return 0;
}
long aur_ftell(FILE *f) {
  long pos = ftell(f);
  return pos < 0 ? -1 : pos - pushed(f);
}
void aur_rewind(FILE *f) {
  aur_fseek(f, 0, SEEK_SET);
  clearerr(f);
}
int fseeko(FILE *f, off_t offset, int whence) { return aur_fseek(f, offset, whence); }
off_t ftello(FILE *f) { return aur_ftell(f); }
int fputc(int c, FILE *f) {
  unsigned char byte = c;
  return fwrite(&byte, 1, 1, f) == 1 ? byte : EOF;
}
int putc(int c, FILE *f) { return fputc(c, f); }

int optopt, opterr = 1;

// POSIX short options. Stop at the first operand and do not reorder argv.
int getopt(int argc, char *const *argv, const char *spec) {
  static const char *next;
  optarg = NULL;
  if (!optind) {
    optind = 1;
    next = NULL;
  }
  if (!next || !*next) {
    if (optind >= argc || argv[optind][0] != '-' || !argv[optind][1]) return -1;
    next = argv[optind++] + 1;
    if (!strcmp(next, "-")) {
      next = NULL;
      return -1;
    }
  }
  int c = (unsigned char)*next++;
  const char *p = strchr(spec, c);
  if (!p || c == ':') {
    optopt = c;
    if (opterr && *spec != ':') fprintf(stderr, "invalid option: -%c\n", c);
    return '?';
  }
  if (p[1] == ':') {
    if (*next) optarg = (char *)next;
    else if (p[2] != ':') {
      if (optind >= argc) {
        optopt = c;
        if (*spec == ':') return ':';
        if (opterr) fprintf(stderr, "missing argument: -%c\n", c);
        return '?';
      }
      optarg = argv[optind++];
    }
    next = NULL;
  }
  return c;
}

size_t strspn(const char *s, const char *set) {
  size_t n = 0;
  while (s[n] && strchr(set, s[n])) ++n;
  return n;
}
size_t strcspn(const char *s, const char *set) {
  size_t n = 0;
  while (s[n] && !strchr(set, s[n])) ++n;
  return n;
}
char *strpbrk(const char *s, const char *set) {
  s += strcspn(s, set);
  return *s ? (char *)s : NULL;
}
char *strtok_r(char *s, const char *delims, char **next) {
  if (!s) s = *next;
  if (!s) return NULL;
  s += strspn(s, delims);
  *next = s + strcspn(s, delims);
  if (**next) *(*next)++ = 0;
  return *s ? s : NULL;
}
char *strtok(char *s, const char *delims) {
  static char *next;
  return strtok_r(s, delims, &next);
}
char *strcat(char *dest, const char *s) {
  strcpy(dest + strlen(dest), s);
  return dest;
}
size_t strnlen(const char *s, size_t n) {
  size_t i = 0;
  while (i < n && s[i]) ++i;
  return i;
}
char *strncat(char *dest, const char *s, size_t n) {
  char *p = dest + strlen(dest);
  n = strnlen(s, n);
  memcpy(p, s, n);
  p[n] = 0;
  return dest;
}
void *memchr(const void *ptr, int c, size_t n) {
  const unsigned char *p = ptr;
  while (n--) {
    if (*p == (unsigned char)c) return (void *)p;
    ++p;
  }
  return NULL;
}

// Little-endian i386. Use 16-bit limbs to avoid compiler runtime helpers for
// wide multiplication and division, with 32-bit carry for bases up to 36.
typedef union { uint64_t number; uint16_t limb[4]; } magnitude;

static unsigned digit(int c) {
  if (isdigit(c)) return c - '0';
  return isalpha(c) ? tolower(c) - 'a' + 10 : 36;
}

static uint64_t parse(const char *s, char **end, int base, uint64_t limit, int sign) {
  if (end) *end = (char *)s;
  if (base && (base < 2 || base > 36)) {
    errno = EINVAL;
    return 0;
  }
  while (isspace((unsigned char)*s)) ++s;
  int neg = *s == '-';
  if (neg || *s == '+') ++s;
  if (neg && sign) ++limit;
  if ((!base || base == 16) && *s == '0' && (s[1] == 'x' || s[1] == 'X') && digit(s[2]) < 16) {
    base = 16;
    s += 2;
  }
  if (!base) base = *s == '0' ? 8 : 10;
  const char *first = s;
  magnitude v = {0};
  int overflow = 0;
  for (;; ++s) {
    unsigned carry = digit((unsigned char)*s);
    if (carry >= (unsigned)base) break;
    if (overflow) continue;
    for (int i = 0; i < 4; ++i) {
      carry += v.limb[i] * (unsigned)base;
      v.limb[i] = carry;
      carry >>= 16;
    }
    overflow = carry || v.number > limit;
  }
  if (end && s != first) *end = (char *)s;
  if (overflow) {
    errno = ERANGE;
    return neg && sign ? 0 - limit : limit;
  }
  return neg ? 0 - v.number : v.number;
}

long strtol(const char *s, char **end, int base) { return parse(s, end, base, INT32_MAX, 1); }
unsigned long strtoul(const char *s, char **end, int base) { return parse(s, end, base, UINT32_MAX, 0); }
intmax_t strtoimax(const char *s, char **end, int base) { return parse(s, end, base, INTMAX_MAX, 1); }
uintmax_t strtoumax(const char *s, char **end, int base) { return parse(s, end, base, UINTMAX_MAX, 0); }
int atoi(const char *s) { return strtol(s, NULL, 10); }
long atol(const char *s) { return strtol(s, NULL, 10); }

// Validate the complete format before reading any bytes or touching the
// output pointer. Unbounded %s is deliberately outside this small profile.
int scanf(const char *fmt, ...) {
  if (*fmt++ != '%') goto unsupported;
  unsigned width = 0;
  while (isdigit(*fmt)) {
    unsigned d = *fmt++ - '0';
    if (width > (INT32_MAX - d) / 10u) goto unsupported;
    width = width * 10 + d;
  }
  if (!width || *fmt != 's' || fmt[1]) goto unsupported;
  int c;
  do c = aur_getchar(); while (isspace(c));
  if (c == EOF) return EOF;
  va_list args;
  va_start(args, fmt);
  char *out = va_arg(args, char *);
  va_end(args);
  for (;;) {
    *out++ = (char)c;
    if (!--width) break;
    c = aur_getchar();
    if (c == EOF) break;
    if (isspace(c)) {
      ungetc(c, stdin);
      break;
    }
  }
  *out = 0;
  return 1;
unsupported:
  errno = EINVAL;
  return EOF;
}

int sscanf(const char *s, const char *fmt, ...) {
  if (*fmt != '%' || !fmt[1] || fmt[2] || !strchr("diuoxX", fmt[1])) {
    errno = EINVAL;
    return EOF;
  }
  while (isspace((unsigned char)*s)) ++s;
  if (!*s) return EOF;
  char type = fmt[1], *end;
  int saved = errno;
  errno = 0;
  va_list args;
  va_start(args, fmt);
  if (type == 'd' || type == 'i') {
    long n = strtol(s, &end, type == 'i' ? 0 : 10);
    if (end != s && !errno) *va_arg(args, int *) = n;
  } else {
    unsigned long n = strtoul(s, &end, type == 'u' ? 10 : type == 'o' ? 8 : 16);
    if (end != s && !errno) *va_arg(args, unsigned *) = n;
  }
  va_end(args);
  if (errno) return 0;
  errno = saved;
  return end != s;
}

// Extend stdout's integer formats with C99 length modifiers. Field widths
// retain the compact formatter's 4096 cap. No floating point or precision.
int vprintf(const char *fmt, va_list args) {
  int count = 0;
  while (*fmt) {
    size_t len = strcspn(fmt, "%");
    if (len) {
      if (len > INT32_MAX - (unsigned)count || fwrite(fmt, 1, len, stdout) != len) return -1;
      count += len;
      fmt += len;
      if (!*fmt) break;
    }
    ++fmt;
    int zero = *fmt == '0';
    unsigned width = 0;
    while (isdigit(*fmt)) {
      width = width * 10 + *fmt++ - '0';
      if (width > 4096) {
        errno = EOVERFLOW;
        return -1;
      }
    }
    char size = 0;
    if (*fmt && strchr("lhjzt", *fmt)) {
      size = *fmt++;
      if ((size == 'l' || size == 'h') && *fmt == size) {
        size = size == 'l' ? 'j' : 'b';
        ++fmt;
      }
    }
    char c = *fmt++;
    char digits[24];
    const char *s = digits;
    int neg = 0;
    if (c == 's' && !size) {
      s = va_arg(args, const char *);
      len = strlen(s);
    } else if ((c == 'c' || c == '%') && !size) {
      digits[0] = c == 'c' ? (char)va_arg(args, int) : '%';
      len = 1;
    } else if (c && strchr("diuoxX", c)) {
      magnitude v;
      if (c == 'd' || c == 'i') {
        int64_t n = size == 'j' ? va_arg(args, int64_t) : va_arg(args, int);
        if (size == 'h') n = (short)n;
        if (size == 'b') n = (signed char)n;
        neg = n < 0;
        v.number = neg ? 0 - (uint64_t)n : (uint64_t)n;
      } else {
        v.number = size == 'j' ? va_arg(args, uint64_t) : va_arg(args, unsigned);
        if (size == 'h') v.number = (unsigned short)v.number;
        if (size == 'b') v.number = (unsigned char)v.number;
      }
      unsigned base = (c == 'x' || c == 'X') ? 16 : c == 'o' ? 8 : 10;
      const char *alphabet = c == 'X' ? "0123456789ABCDEF" : "0123456789abcdef";
      len = 0;
      do {
        unsigned rem = 0;
        for (int i = 3; i >= 0; --i) {
          unsigned n = (rem << 16) | v.limb[i];
          v.limb[i] = n / base;
          rem = n % base;
        }
        digits[sizeof digits - ++len] = alphabet[rem];
      } while (v.number);
      s = digits + sizeof digits - len;
    } else {
      errno = EINVAL;
      return -1;
    }
    if (neg && zero && putchar('-') == EOF) return -1;
    while (width > len + neg) {
      if (putchar(zero ? '0' : ' ') == EOF) return -1;
      --width;
      ++count;
    }
    if (neg && !zero && putchar('-') == EOF) return -1;
    if (fwrite(s, 1, len, stdout) != len) return -1;
    count += len + neg;
  }
  return count;
}

int aur_printf(const char *fmt, ...) {
  va_list args;
  va_start(args, fmt);
  int rc = vprintf(fmt, args);
  va_end(args);
  return rc;
}

void perror(const char *s) {
  int saved = errno;
  if (s && *s) fprintf(stderr, "%s: ", s);
  fprintf(stderr, "%s\n", strerror(saved));
  errno = saved;
}

static void message(const char *fmt, va_list ap, int with_errno) {
  int saved = errno;
  fprintf(stderr, "%s: ", program);
  if (fmt) vfprintf(stderr, fmt, ap);
  if (with_errno) fprintf(stderr, "%s%s", fmt ? ": " : "", strerror(saved));
  fputc('\n', stderr);
  errno = saved;
}

void warn(const char *fmt, ...) {
  va_list ap;
  va_start(ap, fmt);
  message(fmt, ap, 1);
  va_end(ap);
}
void warnx(const char *fmt, ...) {
  va_list ap;
  va_start(ap, fmt);
  message(fmt, ap, 0);
  va_end(ap);
}
_Noreturn void err(int code, const char *fmt, ...) {
  va_list ap;
  va_start(ap, fmt);
  message(fmt, ap, 1);
  va_end(ap);
  exit(code);
}
_Noreturn void errx(int code, const char *fmt, ...) {
  va_list ap;
  va_start(ap, fmt);
  message(fmt, ap, 0);
  va_end(ap);
  exit(code);
}

// Linux i386 time32. A kernel with no clock must propagate an error.
_Static_assert(sizeof(time_t) == 4 && sizeof(struct timeval) == 8 &&
               sizeof(struct timespec) == 8, "i386 time32 only");

static long time_result(int rc) {
  if ((unsigned)rc < (unsigned)-4095) return rc;
  errno = -rc;
  return -1;
}

time_t time(time_t *output) {
  int rc = xos_call(xlc_api, 13, (uintptr_t)output, 0, 0);
  return time_result(rc);
}
int gettimeofday(struct timeval *tv, void *tz) {
  return time_result(xos_call(xlc_api, 78, (uintptr_t)tv, (uintptr_t)tz, 0));
}
int clock_gettime(clockid_t id, struct timespec *tp) {
  return time_result(xos_call(xlc_api, 265, id, (uintptr_t)tp, 0));
}

static int leap(int y) {
  return !(y % 4) && ((y % 100) || !(y % 400));
}

struct tm *gmtime_r(const time_t *stamp, struct tm *out) {
  static const int days_in_month[12] = {31,28,31,30,31,30,31,31,30,31,30,31};
  int days = *stamp / 86400, sec = *stamp % 86400;
  if (sec < 0) {
    sec += 86400;
    --days;
  }
  out->tm_hour = sec / 3600;
  out->tm_min = sec / 60 % 60;
  out->tm_sec = sec % 60;
  out->tm_wday = ((days + 4) % 7 + 7) % 7;
  int year = 1970;
  while (days < 0) days += 365 + leap(--year);
  while (days >= 365 + leap(year)) days -= 365 + leap(year++);
  out->tm_year = year - 1900;
  out->tm_yday = days;
  int month = 0;
  for (;;) {
    int length = days_in_month[month] + (month == 1 && leap(year));
    if (days < length) break;
    days -= length;
    ++month;
  }
  out->tm_mon = month;
  out->tm_mday = days + 1;
  out->tm_isdst = 0;
  return out;
}

// This profile has no timezone database or DST. Local time is UTC.
struct tm *localtime_r(const time_t *stamp, struct tm *out) {
  return gmtime_r(stamp, out);
}
struct tm *gmtime(const time_t *stamp) {
  static struct tm result;
  return gmtime_r(stamp, &result);
}
struct tm *localtime(const time_t *stamp) { return gmtime(stamp); }

// Deterministic non-cryptographic sequence, independent of libc's rand ABI.
static uint32_t state = 1;
void srandom(unsigned seed) { state = seed ? seed : 1; }
long random(void) {
  state ^= state << 13;
  state ^= state >> 17;
  state ^= state << 5;
  return state >> 1;
}
