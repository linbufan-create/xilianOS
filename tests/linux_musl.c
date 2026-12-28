// SPDX-License-Identifier: GPL-3.0-only
// No XilianOS headers, startup objects, or runtime. Run this ELF on Linux and PC.
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/syscall.h>
#include <unistd.h>

static _Thread_local volatile int initialized = 42;
static _Thread_local volatile int empty;

int main(int argc, char **argv) {
  if (initialized != 42 || empty != 0) return 7;
  empty = initialized++;
  if (empty != 42 || initialized != 43) return 8;
  if (argc != 2 || strcmp(argv[1], "check")) return 1;
  pid_t tid = syscall(SYS_gettid);
  int marker = 123;
  if (tid <= 0 || tid != getpid() ||
      syscall(SYS_set_tid_address, &marker) != tid || marker != 123 ||
      syscall(SYS_set_tid_address, NULL) != tid) return 2;
  errno = 0;
  if (close(-1) != -1 || errno != EBADF) return 3;
  char *p = malloc(8192);
  if (!p) return 4;
  memset(p, 'x', 8192);
  int fd = open("/dev/null", O_WRONLY);
  if (fd < 0) return 5;
  if (write(fd, p, 8192) != 8192) return 9;
  if (close(fd)) return 10;
  free(p);
  if (puts("i386 musl OK") < 0 || fflush(stdout)) return 6;
  return 0;
}
