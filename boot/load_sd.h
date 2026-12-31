// SPDX-License-Identifier: GPL-3.0-only
// Shared read-only XOS1 loader. Include after the FAT backend.
#include "image.h"

// Cold boot owns the entire low staging area. A running kernel must not
// overwrite live RAMFS at 0x60000 while validating a large SD candidate.
#ifdef XOS_STAGE1
#define SD_STAGE 0x40000u
static const uint8_t handoff[] = {
#include "../build/handoff.inc"
};
#else
#include "../kernel/elf32.h"
#define SD_STAGE APP_BASE
_Static_assert(APP_BASE == 0x100000u, "Match handoff_warm in scripts/handoff.ps1");
static const uint8_t handoff[] = {
#include "../build/handoff_warm.inc"
};
#endif

static int load_sd_file(const char *path) {
  uint8_t *stage = (uint8_t *)SD_STAGE;
  FIL file;
  UINT got = 0;
  con_puts("XOS SD BOOT\r\n");
  if (!mount_card(0) || f_open(&file, path, FA_READ) != FR_OK) {
    con_puts("No ");
    con_puts(path+1);
    con_puts("\r\n");
    return 0;
  }
  unsigned size = f_size(&file);
  budget = 1536;
  int ok = size <= XOS_MAX_KERNEL + 16 && f_read(&file, stage, size, &got) == FR_OK;
  f_close(&file);
  if (!ok || got != size || !image_ok(stage, size)) {
    con_puts("Bad XOS1 image\r\n");
    return 0;
  }
  con_puts("XOS1 CRC OK bytes=");
  number(size - 16);
  con_puts("\r\n");
  return 1;
}

static int load_sd(void) { return load_sd_file("/XOSBOOT.BIN"); }

#ifdef XOS_HD_BOOT
// Leave the original recovery file untouched. Check every image independently.
static int load_sd_hd(void) {
  con_puts("Trying XOSHD.BIN\r\n");
  return load_sd_file("/XOSHD.BIN") || load_sd();
}
#endif

static void start_sd(void) {
  memcpy((void *)0x80000, handoff, sizeof handoff);
  ((void (*)(void))0x80000)();
}
