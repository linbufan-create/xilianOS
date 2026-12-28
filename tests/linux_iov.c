// SPDX-License-Identifier: GPL-3.0-only
// Guest for both Linux i386 and XilianOS. Use a private empty directory.
#include "tools/tool.h"

#define CHECK(x) do { if (!(x)) return __LINE__; } while (0)
enum { MAX_IOV = 1024, CREATE_EXCL_RW = 0xc2 };
struct iov { void *base; u32 len; };
static struct iov vec[MAX_IOV];

int tool_main(int argc, char **argv) {
  CHECK(argc == 2 && !call(12, PTR(argv[1]), 0, 0));
  int fd = call(5, PTR("iov.test"), CREATE_EXCL_RW, 0600);
  CHECK(fd >= 3 && !call(10, PTR("iov.test"), 0, 0));

  // XilianOS reuses the idle ELF staging area for its private snapshot.
  // Neither the guest table nor the read/write buffers may alias that area.
  if (argv[1][0] == '/' && argv[1][1] == 'r' && argv[1][2] == 'a' &&
      argv[1][3] == 'm' && argv[1][4] == '/') {
    CHECK(call(146, fd, 0x40000, MAX_IOV) == -14);
    vec[MAX_IOV-1] = (struct iov){(void *)0x40000, 1};
    CHECK(call(146, fd, PTR(vec), MAX_IOV) == -14);
    CHECK(call(145, fd, PTR(vec), MAX_IOV) == -14);
  }
  vec[MAX_IOV-1] = (struct iov){"abcdefghij", 10};
  CHECK(call(146, fd, PTR(vec), MAX_IOV+1) == -22);
  CHECK(call(146, fd, PTR(vec), MAX_IOV) == 10);
  CHECK(call(19, fd, 0, 1) == 10 && !call(19, fd, 0, 0));

  // The first destination destroys the entire last descriptor. readv must
  // still deliver the last two bytes using the original pointer and length.
  char tail[3] = {0, 0, '!'};
  vec[0] = (struct iov){&vec[MAX_IOV-1], sizeof vec[0]};
  vec[MAX_IOV-1] = (struct iov){tail, 2};
  CHECK(call(145, fd, PTR(vec), MAX_IOV+1) == -22);
  CHECK(call(145, fd, PTR(vec), MAX_IOV) == 10);
  CHECK(PTR(vec[MAX_IOV-1].base) == 0x64636261 && vec[MAX_IOV-1].len == 0x68676665);
  CHECK(tail[0] == 'i' && tail[1] == 'j' && tail[2] == '!');
  CHECK(!call(6, fd, 0, 0));
  out("i386 IOV_MAX OK\n");
  return 0;
}
