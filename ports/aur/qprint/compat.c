// SPDX-License-Identifier: GPL-3.0-only
// Linux i386 file handling and exact long-option names for qprint 1.1.
#include "compat.h"
#include <sys/stat.h>
#include <fcntl.h>
#include "internal.h"

static FILE *input;
static int pending = EOF;

int qp_options(int argc, char *const *argv) {
  static const struct option opts[] = {
    {"binary", no_argument, NULL, 'b'},
    {"copyright", no_argument, NULL, 'C'},
    {"decode", no_argument, NULL, 'd'},
    {"encode", no_argument, NULL, 'e'},
    {"ebcdic", no_argument, NULL, 'i'},
    {"noerrcheck", no_argument, NULL, 'n'},
    {"paranoid", no_argument, NULL, 'p'},
    {"help", no_argument, NULL, 'u'},
    {"version", no_argument, NULL, 'V'},
    {0}
  };
  int key = getopt_long(argc, argv, "bdeinpu", opts, NULL);
  if (key == '?') exit(2);
  return key;
}

// Read ordinary named files or redirected stdin. Never truncate an output
// path, even when input and output refer to the same file.
FILE *qp_open(const char *path, const char *mode) {
  struct stat st;
  if (*mode != 'r' || stat(path, &st) || !S_ISREG(st.st_mode)) return NULL;
  // At most one input file. A fixed libc stream keeps the allocator out of
  // this filter, bringing its complete install archive within one tar record.
  static FILE named;
  named.fd = open(path, O_RDONLY);
  if (named.fd < 0) return NULL;
  input = &named;
  return input;
}

// The upstream CR/LF normalizer requires one byte of lookahead, including
// on non-seekable stdin. No lseek or file-position changes are needed.
int qp_getc(FILE *stream) {
  if (pending == EOF) return fgetc(stream);
  int c = pending;
  pending = EOF;
  return c;
}

void qp_ungetc(int c, FILE *stream) {
  (void)stream;
  pending = c;
}

void qp_putc(int c, FILE *stream) {
  unsigned char byte = (unsigned char)c;
  if (fwrite(&byte, 1, 1, stream) != 1) {
    fputs("qprint: write failed\n", stderr);
    exit(2);
  }
}

int main(int argc, char **argv) {
  int status = qp_main(argc, argv);
  int failed = ferror(input ? input : stdin);
  if (input) close(input->fd);
  if (failed || ferror(stdout)) {
    fputs(failed ? "qprint: read failed\n" : "qprint: write failed\n", stderr);
    return 2;
  }
  return status;
}
