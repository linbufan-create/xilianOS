// SPDX-License-Identifier: GPL-3.0-only
// Test-only block source. No SPI access. FAT32 at MBR p2, one sector/cluster.
#include "tn20.h"
#include "string.h"
#define XILIAN32_SD_H
#define XOS_NO_MEDIA_WRITE
static const uint8_t elf_file[] = {
#ifdef XOS_LINUX_PROBE
#include "../build/i386.inc"
#else
#include "../build/demo.inc"
#endif
};
_Static_assert(sizeof elf_file <= 40 * 512, "Fixture FAT capacity");
static const uint8_t libtest_file[] = {
#include "../build/libtest.inc"
};
_Static_assert(sizeof libtest_file <= 40 * 512, "Fixture libc app capacity");
static const uint8_t sys_file[] = {
#include "../build/syscheck.inc"
};
_Static_assert(sizeof sys_file <= 20 * 512, "Fixture syscall app capacity");
static const uint8_t status_file[] = {
#include "../build/status.inc"
};
_Static_assert(sizeof status_file <= 16 * 512, "Fixture status app capacity");
static int sd_init(void) { return 0; }
static void sd_release(void) {}

static void store32(uint8_t *p, uint32_t n) {
  for (unsigned i = 0; i < 4; ++i) {
    *p++ = (uint8_t)n;
    n >>= 8;
  }
}

static int sd_read_block(uint32_t lba, uint8_t *p) {
  memset(p, 0, 512);
  if (!lba || lba == 2048) {
    p[510] = 0x55;
    p[511] = 0xaa;
  }
  switch (lba) {
    case 0:
      p[466] = 0x0c;
      store32(p + 470, 2048);
      store32(p + 474, 70000);
      break;
    case 2048:
      p[0] = 0xeb;
      p[12] = 2;
      p[13] = 1;
      p[14] = 32;
      p[16] = 1;
      store32(p + 32, 70000);
      store32(p + 36, 550);
      store32(p + 44, 2);
      memcpy(p + 82, "FAT32   ", 8);
      break;
    case 2080:
      store32(p + 8, 0x0fffffff);
      store32(p + 12, 9);
      for (unsigned j = 0; j * 512 < sizeof libtest_file; ++j)
        store32(p + (50 + j) * 4, (j + 1) * 512 < sizeof libtest_file ? 51 + j : 0x0fffffff);
      for (unsigned j = 0; j * 512 < sizeof sys_file; ++j)
        store32(p + (90 + j) * 4, (j + 1) * 512 < sizeof sys_file ? 91 + j : 0x0fffffff);
      store32(p + 36, 0x0fffffff);
      for (unsigned j = 0; j * 512 < sizeof status_file; ++j)
        store32(p + (112 + j) * 4, (j + 1) * 512 < sizeof status_file ? 113 + j : 0x0fffffff);
      for (unsigned j = 0; j * 512 < sizeof elf_file; ++j)
        store32(p + (10 + j) * 4, (j + 1) * 512 < sizeof elf_file ? 11 + j : 0x0fffffff);
      break;
    case 2630:
      memcpy(p, "MESSAGE TXT", 11);
      p[26] = 3;
      store32(p + 28, 524);
      memcpy(p + 32, "EMPTY   TXT", 11);
      memcpy(p + 64, "BROKEN  TXT", 11);
      p[64 + 26] = 4;
      store32(p + 64 + 28, 1);
      memcpy(p + 96, "HELLO   ELF", 11);
      p[96 + 26] = 10;
      store32(p + 96 + 28, sizeof elf_file);
      memcpy(p + 128, "STATUS  ELF", 11);
      p[128 + 26] = 112;
      store32(p + 128 + 28, sizeof status_file);
      memcpy(p + 160, "SYSCHECKELF", 11);
      p[160 + 26] = 90;
      store32(p + 160 + 28, sizeof sys_file);
      memcpy(p + 192, "LIBTEST ELF", 11);
      p[192 + 26] = 50;
      store32(p + 192 + 28, sizeof libtest_file);
      break;
    case 2631:
      memset(p, 'A', 511);
      p[511] = 13;
      break;
    case 2637:
      memcpy(p, "\nxos> \033hello", 12);
      break;
    default:
      if (lba >= 2740 && lba < 2756) {
        unsigned off = (lba - 2740) * 512;
        if (off >= sizeof status_file) return 1;
        unsigned left = sizeof status_file - off;
        memcpy(p, status_file + off, left > 512 ? 512 : left);
        return 0;
      }
      if (lba >= 2718 && lba < 2738) {
        unsigned off = (lba - 2718) * 512;
        if (off >= sizeof sys_file) return 1;
        unsigned left = sizeof sys_file - off;
        memcpy(p, sys_file + off, left > 512 ? 512 : left);
        return 0;
      }
      if (lba >= 2678 && lba < 2718) {
        unsigned off = (lba - 2678) * 512;
        if (off >= sizeof libtest_file) return 1;
        unsigned left = sizeof libtest_file - off;
        memcpy(p, libtest_file + off, left > 512 ? 512 : left);
        return 0;
      }
      if (lba >= 2638 && lba < 2678) {
        unsigned off = (lba - 2638) * 512;
        if (off >= sizeof elf_file) return 1;
        unsigned left = sizeof elf_file - off;
        memcpy(p, elf_file + off, left > 512 ? 512 : left);
        return 0;
      }
      return 1;
  }
  return 0;
}
#include "../kernel/fs.c"
