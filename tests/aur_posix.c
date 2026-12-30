// SPDX-License-Identifier: GPL-3.0-only
// The same automatic profile ELF runs on Linux i386 and the full XilianOS.
#include <errno.h>
#include <fcntl.h>
#include <stdio.h>
#include <string.h>
#include <sys/mman.h>
#include <unistd.h>

#define CHECK(expr) do { if (!(expr)) { printf("failure %d\n", __LINE__); return 1; } } while (0)

int main(int argc, char **argv) {
  CHECK(argc == 2);
  int page = getpagesize(), prot = PROT_READ | PROT_WRITE;
  CHECK(page == 4096);
  int fd = open(argv[1], O_CREAT | O_EXCL | O_RDWR, 0600u);
  CHECK(fd >= 3 && write(fd, "hello", 5) == 5);
  int copy = dup(fd);
  CHECK(copy >= 3 && copy != fd && dup2(copy, copy) == copy);
  CHECK(dup2(copy, 18) == 18 && dup3(18, 19, O_CLOEXEC) == 19);
  CHECK(dup3(19, 19, 0) == -1 && errno == EINVAL);
  CHECK(dup(-1) == -1 && errno == EBADF);
  CHECK(lseek(copy, 1, SEEK_SET) == 1);
  char buf[8];
  CHECK(read(18, buf, 2) == 2 && !memcmp(buf, "el", 2));
  CHECK(lseek(fd, 0, SEEK_CUR) == 3);
  CHECK(pread(19, buf, 1, -1) == -1 && errno == EINVAL);
  CHECK(pwrite(copy, "xy", 2, page) == 2);
  CHECK(pread(fd, buf, 3, page) == 2 && !memcmp(buf, "xy", 2));
  CHECK(pread(fd, buf, 1, page + 2) == 0);
  CHECK(lseek(18, 0, SEEK_CUR) == 3);
  CHECK(mmap(NULL, page, prot, MAP_PRIVATE, fd, 1) == MAP_FAILED && errno == EINVAL);
  char *snapshot = mmap(NULL, page, prot, MAP_PRIVATE, copy, page);
  CHECK(snapshot != MAP_FAILED && !memcmp(snapshot, "xy", 2) && !snapshot[2]);
  snapshot[0] = 'z';
  CHECK(pread(18, buf, 1, page) == 1 && buf[0] == 'x');
  CHECK(!close(fd) && !close(copy) && !close(18) && !close(19));
  CHECK(pwrite(fd, "x", 1, 0) == -1 && errno == EBADF);
  CHECK(!unlink(argv[1]) && snapshot[1] == 'y' && !munmap(snapshot, page));
  CHECK(mmap(NULL, 0, prot, MAP_PRIVATE | MAP_ANON, -1, 0) == MAP_FAILED && errno == EINVAL);
  char *p = mmap(NULL, page, prot, MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
  CHECK(p != MAP_FAILED && !p[0] && !p[page-1]);
  p[page-1] = '!';
  CHECK(munmap(p+1, page) == -1 && errno == EINVAL);
  CHECK(mremap(p, page, 0, 0) == MAP_FAILED && errno == EINVAL);
  p = mremap(p, page, page * 2, MREMAP_MAYMOVE);
  CHECK(p != MAP_FAILED && p[page-1] == '!' && !p[page] && !p[2*page-1]);
  CHECK(mremap(p, page * 2, page, 0) == p && p[page-1] == '!');
  CHECK(!munmap(p, page));
  if (argv[1][0] == '/') {
    CHECK(mmap(NULL, page, prot, MAP_SHARED | MAP_ANON, -1, 0) == MAP_FAILED);
    CHECK(errno == EOPNOTSUPP);
  }
  puts("AUR POSIX OK");
  return 0;
}
