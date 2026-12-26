// SPDX-License-Identifier: GPL-3.0-only
// Exercise the real FatFs, sector overlay and commit order on a synthetic MBR.
#include <stdint.h>
#include <stdio.h>
#include <assert.h>
#include <string.h>
#define XILIAN32_SD_H
#define XOS_HOST_SD
static void tn20_putc(char c) { (void)c; }
static void tn20_puts(const char *s) { (void)s; }
static int sd_init(void) { return 0; }
static void sd_release(void) {}
static int writable_media(void) { return 1; }
enum { BASE_LBA = 2048, ROOT = BASE_LBA + 32 + 1100 };
static uint8_t disk[ROOT + 512][512];
static unsigned writes, fail_at, last;
static int sd_read_block(uint32_t s, uint8_t *b) {
  if (s >= ROOT + 512) return 1;
  memcpy(b, disk[s], 512);
  return 0;
}
static int sd_write_block(uint32_t s, const uint8_t *b) {
  assert(s > BASE_LBA && s < ROOT + 512);
  last = s;
  if (++writes == fail_at) return 1;
  memcpy(disk[s], b, 512);
  return 0;
}
#include "../kernel/fs.c"
#include "../boot/image.h"
static void store(uint8_t *p, unsigned v) {
  for (int i = 0; i < 4; ++i) { p[i] = (uint8_t)v; v >>= 8; }
}
static void setup(void) {
  memset(disk, 0, sizeof disk);
  writes = fail_at = uncertain = 0;
  uint8_t *p = disk[0];
  p[510] = 85; p[511] = 170; p[450] = 12;
  store(p + 454, BASE_LBA); store(p + 458, 70000);
  p = disk[BASE_LBA];
  p[510] = 85; p[511] = 170; p[0] = 235; p[12] = 2; p[13] = 1;
  p[14] = 32; p[16] = 2; p[48] = 1;
  store(p + 32, 70000); store(p + 36, 550); store(p + 44, 2);
  memcpy(p + 82, "FAT32   ", 8);
  p = disk[BASE_LBA + 1];
  store(p, 0x41615252); store(p + 484, 0x61417272); store(p + 508, 0xaa550000);
  for (unsigned i = 0; i < 2; ++i) {
    p = disk[BASE_LBA + 32 + i * 550];
    store(p, 0x0ffffff8); store(p + 4, 0x0fffffff); store(p + 8, 0x0fffffff);
  }
  memcpy(disk[ROOT], "KEEP    TXT", 11);
}

int main(int argc, char **argv) {
  static uint8_t image[0x30011];
  assert(argc == 2);
  FILE *in = fopen(argv[1], "rb");
  assert(in);
  unsigned size = fread(image, 1, sizeof image, in);
  fclose(in);
  assert(size > 32768 + 16 && image_ok(image, size));
  image[40] ^= 1;
  assert(!image_ok(image, size));
  image[40] ^= 1;
  assert(!image_ok(image, size - 1));
  setup();
  assert(fs_publish("KEEP.TXT", image, size) == -17 && !writes);
  assert(fs_publish("../OUT", image, size) == -22 && !writes);
  disk[BASE_LBA + 582][32] = 1;
  assert(fs_publish("NEW.BIN", image, size) < 0 && !writes);
  setup();
  assert(!fs_publish("XOSBOOT.BIN", image, size));
  assert(last == ROOT && !memcmp(disk[ROOT], "KEEP    TXT", 11));
  unsigned total = writes;
  assert(fs_publish("XOSBOOT.BIN", image, size) == -17 && writes == total);
  for (unsigned i = 1; i <= total; ++i) {
    setup();
    fail_at = i;
    assert(fs_publish("NEW.BIN", image, size) == -84);
    assert(!disk[ROOT][32] && writes == i);
    assert(fs_publish("OTHER.TXT", image, 3) == -84 && writes == i);
  }
  printf("SD PUBLISH PASS, %u fault positions, XOS1 CRC PASS\n", total);
  return 0;
}
