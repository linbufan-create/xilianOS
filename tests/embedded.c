// SPDX-License-Identifier: GPL-3.0-only
// Round-trip the built-in payload and reject invalid input without a board.
#include <assert.h>
#include <stdio.h>
#include <string.h>
#include "../boot/image.h"
#include "../boot/unpack.h"

static const uint8_t src[] = {
#include "../build/packed.inc"
};
static uint8_t dst[XOS_MAX_KERNEL + 16], ref[sizeof dst];

int main(int argc, char **argv) {
  assert(argc == 2);
  FILE *file = fopen(argv[1], "rb");
  assert(file);
  unsigned n = fread(ref, 1, sizeof ref, file);
  assert(fgetc(file) == EOF && !ferror(file));
  fclose(file);
  assert(image_ok(ref, n));
  assert(unpack(src, sizeof src, dst, sizeof dst) == n);
  assert(!memcmp(dst, ref, n) && image_ok(dst, n));
  dst[n - 1] ^= 1;
  assert(!image_ok(dst, n));
  dst[n - 1] = 0x5a;
  assert(!unpack(src, sizeof src, dst, n - 1) && dst[n - 1] == 0x5a);
  assert(!image_ok(dst, unpack(src, sizeof src - 1, dst, sizeof dst)));
  const uint8_t zero[] = {0x10, 42, 0, 0, 0};
  const uint8_t far[] = {0x10, 42, 2, 0, 0};
  const uint8_t cut[] = {0xf0, 255};
  const uint8_t overlap[] = {0x13, 42, 1, 0, 0x50, 1, 2, 3, 4, 5};
  assert(!unpack(zero, sizeof zero, dst, sizeof dst));
  assert(!unpack(far, sizeof far, dst, sizeof dst));
  assert(!unpack(cut, sizeof cut, dst, sizeof dst));
  assert(unpack(overlap, sizeof overlap, dst, 13) == 13);
  assert(!memcmp(dst, "********\1\2\3\4\5", 13));
  printf("EMBEDDED PASS: %u packed bytes, %u XOS1 bytes, CRC and bounds\n",
         (unsigned)sizeof src, n);
  return 0;
}
