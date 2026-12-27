// SPDX-License-Identifier: GPL-3.0-only
// FAT32 reads plus an explicit create-only publication path. Never remount while FatFs objects are live.
#ifndef XILIAN32_SD_H
#include "sd.h"
#endif
#include <string.h>
#ifdef XOS_STAGE1
#include "../build/fatboot/ff.h"
#include "../build/fatboot/diskio.h"
#else
#include "../build/fatfs/ff.h"
#include "../build/fatfs/diskio.h"
#endif
#if defined(XOS_STAGE1) || defined(XOS_HOST_SD) || defined(XOS_UART_ONLY)
#define con_puts tn20_puts
#define con_putc tn20_putc
#else
#include "console.h"
#endif
#include "vfs.h"

#if FF_MAX_SS != 512 || FF_MIN_SS != 512
#error XilianOS requires FatFs with 512-byte sectors
#endif

static FATFS volume;
static uint8_t mbr[512];
static uint32_t base, span, budget;

#if !FF_FS_READONLY
#include "sd_overlay.h"
#endif

char *strchr(const char *s, int ch) {
  while (*s && *s != (char)ch) ++s;
  return *s == (char)ch ? (char *)s : 0;
}

DSTATUS disk_status(BYTE drive) {
#if !FF_FS_READONLY
  if (!drive && span && staging) return 0;
#endif
  return drive || !span ? STA_NOINIT : STA_PROTECT;
}

DSTATUS disk_initialize(BYTE drive) {
  return disk_status(drive);
}

DRESULT disk_read(BYTE drive, BYTE *dst, LBA_t lba, UINT count) {
  if (drive || !count || lba >= span || count > span - lba) return RES_PARERR;
  while (count--) {
    if (!budget) return RES_ERROR;
    --budget;
#if !FF_FS_READONLY
    int slot = staging ? find_sector(lba) : -1;
    if (slot >= 0) memcpy(dst, changes[slot].data, 512);
    else
#endif
    if (sd_read_block(base + lba, dst)) return RES_ERROR;
    ++lba;
    dst += 512;
  }
  return RES_OK;
}

static uint32_t le32(const uint8_t *p) {
  return p[0] | ((uint32_t)p[1] << 8) | ((uint32_t)p[2] << 16) | ((uint32_t)p[3] << 24);
}

static void number(uint32_t n) {
  char buf[10];
  unsigned i = 0;
  do {
    buf[i++] = '0' + n % 10;
    n /= 10;
  } while (n);
  while (i) con_putc(buf[--i]);
}

static int mount_card(int report) {
  int rc = sd_init();
  if (rc) {
    if (rc != 1) sd_release();
    if (report >= 0) con_puts("SD unavailable\r\n");
    return 0;
  }
  if (sd_read_block(0, mbr)) {
    if (report >= 0) con_puts("SD read failed\r\n");
    return 0;
  }
  if (report > 0) con_puts("SD LBA0: 512 bytes, CRC OK (read only)\r\n");
  if (mbr[510] != 0x55 || mbr[511] != 0xaa) {
    if (report >= 0) con_puts("Invalid boot signature\r\n");
    return 0;
  }
  budget = 256;
  // FAT32 superfloppy uses a BPB directly at sector zero.
  int raw = (mbr[0] == 0xeb || mbr[0] == 0xe9) && !mbr[11] && mbr[12] == 2 &&
            !mbr[17] && !mbr[18] && !mbr[22] && !mbr[23] && le32(mbr + 36);
  for (unsigned i = 0; i < (raw ? 1u : 4u); ++i) {
    const uint8_t *entry = mbr + 446 + 16 * i;
    if (!raw && entry[4] != 0x0b && entry[4] != 0x0c) continue;
    base = raw ? 0 : le32(entry + 8);
    span = raw ? le32(mbr + 32) : le32(entry + 12);
    if ((!raw && !base) || !span || span - 1 > UINT32_MAX - base) continue;
    FRESULT r = f_mount(&volume, "", 1);
    if (r == FR_DISK_ERR) {
      if (report >= 0) con_puts("Volume read failed\r\n");
      return 0;
    }
    if (r != FR_OK || volume.fs_type != FS_FAT32 || volume.volbase != 0) continue;
    if (report > 0) {
      if (raw) con_puts("Superfloppy");
      else {
        con_puts("MBR p");
        number(i + 1);
      }
      con_puts(" FAT32 LBA=");
      number(base);
      con_puts(" sectors=");
      number(span);
      con_puts("\r\n");
    }
    return 1;
  }
  if (report >= 0) con_puts("No supported FAT32 volume\r\n");
  return 0;
}

#ifndef XOS_STAGE1
void fat_probe(void) { mount_card(1); }

#if !defined(XOS_HOST_SD) && !defined(XOS_UART_ONLY)
#include "video.h"
#define XOS_HD_BOOT
#include "../boot/load_sd.h"
void fs_sdboot(void) {
  // Only called at an idle prompt. Preserve the shell on read or CRC failure.
  if (!(video_wide() ? load_sd_hd() : load_sd())) return;
  video_shutdown();
  start_sd();
}
#endif

static union { FIL file; DIR dir; } objects[4];
static unsigned open_count;
#include "sd_publish.h"

static int fs_error(FRESULT r) {
  if (r == FR_NO_FILE || r == FR_NO_PATH) return -2;
  if (r == FR_INVALID_NAME) return -22;
  return -5;
}

static int fat_stat(const char *path, struct xos_stat *st) {
  if (!open_count && !mount_card(-1)) return -5;
  if (path[0] == '/' && !path[1]) {
    st->type = XOS_DT_DIR;
    st->size = 0;
    return 0;
  }
  FILINFO info;
  budget = 256;
  FRESULT r = f_stat(path, &info);
  if (r != FR_OK) return fs_error(r);
  st->type = (info.fattrib & AM_DIR) ? XOS_DT_DIR : XOS_DT_REG;
  st->size = info.fsize;
  return 0;
}

static int fat_open(struct file *f, const char *path) {
  struct xos_stat st;
  int rc = fat_stat(path, &st);
  if (rc) return rc;
  int directory = f->flags == XOS_O_DIRECTORY;
  if (directory && st.type != XOS_DT_DIR) return -20;
  if (!directory && st.type == XOS_DT_DIR) return -21;
  f->object = &objects[f->slot];
  budget = 256;
  FRESULT r = directory ? f_opendir(f->object, path) : f_open(f->object, path, FA_READ);
  if (r != FR_OK) return fs_error(r);
  ++open_count;
  return 0;
}

static int fat_close(struct file *f) {
  FRESULT r = f->flags == XOS_O_DIRECTORY ? f_closedir(f->object) : f_close(f->object);
  --open_count;
  return r == FR_OK ? 0 : -5;
}

static unsigned fat_size(struct file *f) { return f_size((FIL *)f->object); }

// Shell and loader cap total sector reads. Store remaining + 1 to distinguish
// exhaustion from the default per-call syscall policy (zero).
static int fat_next(struct file *f, struct xos_dirent *ent, struct listing *extra) {
  FILINFO info;
  budget = f->budget ? f->budget - 1 : 64;
  FRESULT r = f_readdir(f->object, &info);
  if (f->budget) f->budget = budget + 1;
  if (r != FR_OK) return fs_error(r);
  if (!info.fname[0]) return 0;
  ent->type = (info.fattrib & AM_DIR) ? XOS_DT_DIR : XOS_DT_REG;
  for (unsigned i = 0; i + 1 < sizeof ent->name && info.fname[i]; ++i)
    ent->name[i] = info.fname[i];
  if (extra) {
    extra->size = info.fsize;
    _Static_assert(sizeof info.altname <= sizeof extra->alias, "short alias");
    memcpy(extra->alias, info.altname, sizeof info.altname);
  }
  return sizeof *ent;
}

static int fat_read(struct file *f, void *buf, unsigned count) {
  FIL *file = f->object;
  budget = f->budget ? f->budget - 1 : 256;
  if (f_tell(file) != f->pos &&
      (f_lseek(file, f->pos) != FR_OK || f_tell(file) != f->pos)) return -5;
  UINT got = 0;
  FRESULT r = f_read(file, buf, count, &got);
  if (f->budget) f->budget = budget + 1;
  return r == FR_OK || got ? (int)got : -5;
}

static int fat_rewind(struct file *f) {
  budget = 64;
  FRESULT r = f_readdir(f->object, NULL);
  return r == FR_OK ? 0 : fs_error(r);
}

const struct fs_ops fat_ops = {
  fat_stat, fat_open, fat_close, fat_size, fat_next, fat_read, NULL, NULL, NULL, fat_rewind
};
#endif
