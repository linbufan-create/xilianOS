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
enum { BASE_LBA = 2048, ROOT = BASE_LBA + 32 + 1100, END = ROOT + 3072 };
static uint8_t disk[END][512];
static unsigned writes, fail_at, corrupt_at, last;
static int sd_read_block(uint32_t s, uint8_t *b) {
  if (s >= END) return 1;
  memcpy(b, disk[s], 512);
  return 0;
}
static int sd_write_block(uint32_t s, const uint8_t *b) {
  assert(s > BASE_LBA && s < END);
  last = s;
  if (++writes == fail_at) return 1;
  memcpy(disk[s], b, 512);
  if (writes == corrupt_at) disk[s][511] ^= 1;
  return 0;
}
#include "../kernel/fs.c"
#include "../boot/image.h"
static void store(uint8_t *p, unsigned v) {
  for (int i = 0; i < 4; ++i) { p[i] = (uint8_t)v; v >>= 8; }
}
static void setup(void) {
  memset(disk, 0, sizeof disk);
  writes = fail_at = corrupt_at = uncertain = 0;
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

static void test_index(void) {
  // Probe from the last bucket through zero with two colliding LBAs.
  uint8_t data[512] = {0};
  setup();
  assert(mount_card(-1));
  staging = 1;
  for (unsigned i = 1; i < 4; ++i) {
    data[0] = i;
    assert(disk_write(0, data, BUCKETS * i - 1, 1) == RES_OK);
  }
  data[0] = 9;
  assert(disk_write(0, data, 2 * BUCKETS - 1, 1) == RES_OK);
  for (unsigned i = 1; i < 4; ++i) {
    assert(disk_read(0, data, BUCKETS * i - 1, 1) == RES_OK);
    assert(data[0] == (i == 2 ? 9 : i));
  }
  assert(changed == 3 && !writes);
  staging = 0;
}

static void test_environment(void) {
  static uint8_t image[0xa2000];
  for (unsigned i = 0; i < sizeof image; ++i) image[i] = (uint8_t)(i ^ (i >> 9));
  setup();
  const char *invalid[] = {"", "XAUR.ENV", "XAURZZZZ.ENV", "XAUR0000.ENVX",
                           "XAUR0000.BIN", "XOSBOOT.BIN", "XAUR0000/ENV"};
  for (unsigned i = 0; i < sizeof invalid / sizeof *invalid; ++i)
    assert(fs_publish_env(invalid[i], image, 1) == -22);
  assert(fs_publish("XAUR0001.ENV", image, 0x30011u) == -22);
  assert(fs_publish_env("XAUR0001.ENV", image, 0) == -22);
  assert(fs_publish_env("XAUR0001.ENV", image, sizeof image + 1) == -22);
  assert(!writes);

  // Every other cluster is already allocated. Check the whole chain,
  // both FAT copies, the original data, and the completeness of the file.
  const unsigned sectors = sizeof image / 512;
  for (unsigned i = 0; i < sectors; ++i) {
    unsigned cl = 4 + 2*i;
    for (unsigned j = 0; j < 2; ++j)
      store(disk[BASE_LBA + 32 + j*550 + cl/128] + 4*(cl%128), 0x0fffffff);
    memset(disk[ROOT + cl - 2], 0xa5, 512);
  }
  assert(!fs_publish_env("XAUR0001.ENV", image, sizeof image));
  assert(last == ROOT && !memcmp(disk[ROOT], "KEEP    TXT", 11));
  assert(!memcmp(disk[ROOT] + 32, "XAUR0001ENV", 11));
  assert(le32(disk[ROOT] + 60) == sizeof image);
  for (unsigned i = 0; i < sectors; ++i) {
    unsigned cl = 3 + 2*i;
    for (unsigned j = 0; j < 2; ++j) {
      const uint8_t *p = disk[BASE_LBA + 32 + j*550 + cl/128] + 4*(cl%128);
      assert(le32(p) == (i+1 == sectors ? 0x0fffffffu : cl+2));
    }
    assert(!memcmp(disk[ROOT + cl - 2], image + i*512, 512));
    for (unsigned k = 0; k < 512; ++k) assert(disk[ROOT + cl - 1][k] == 0xa5);
  }
  unsigned total = writes;
  assert(fs_publish_env("XAUR0001.ENV", image, 1) == -17 && writes == total);
  assert(!fs_publish_env("XAUR9999.ENV", image, 513));
  assert(matches("XAUR0001.ENV", image, sizeof image));
  assert(matches("XAUR9999.ENV", image, 513));

  setup();
  disk[BASE_LBA + 582 + 10][0] ^= 1;
  assert(fs_publish_env("XAUR0000.ENV", image, sizeof image) < 0 && !writes);
  setup();
  corrupt_at = sectors;
  assert(fs_publish_env("XAUR0000.ENV", image, sizeof image) == -84);
  assert(writes == sectors && !disk[ROOT][32]);
  assert(fs_publish("NO.TXT", image, 1) == -84 && writes == sectors);
  setup();
  fail_at = sectors + 1;
  assert(fs_publish_env("XAUR0000.ENV", image, sizeof image) == -84);
  assert(!disk[ROOT][32] && writes == fail_at);
  assert(fs_publish_env("XAUR0001.ENV", image, 1) == -84 && writes == fail_at);
  printf("SD ENV PASS, %u fragmented sectors, %u writes\n", sectors, total);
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
  test_index();
  test_environment();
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
