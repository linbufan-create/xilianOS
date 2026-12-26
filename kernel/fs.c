// SPDX-License-Identifier: GPL-3.0-only
// One command owns the disk and FatFs work area until it closes its objects.
#include "sd.h"
#include <string.h>
#include "../build/fatfs/ff.h"
#include "../build/fatfs/diskio.h"
#include "fs.h"

#if !FF_FS_READONLY || FF_MAX_SS != 512 || FF_MIN_SS != 512
#error XilianOS requires read-only FatFs with 512-byte sectors
#endif

static FATFS volume;
static uint8_t mbr[512];
static uint32_t base, span, budget;

char *strchr(const char *s, int ch) {
  while (*s && *s != (char)ch) ++s;
  return *s == (char)ch ? (char *)s : 0;
}

DSTATUS disk_status(BYTE drive) {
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
  while (i) tn20_putc(buf[--i]);
}

static int mount_card(int report) {
  int rc = sd_init();
  if (rc) {
    if (rc != 1) sd_release();
    if (report >= 0) tn20_puts("SD unavailable\r\n");
    return 0;
  }
  if (sd_read_block(0, mbr)) {
    if (report >= 0) tn20_puts("SD read failed\r\n");
    return 0;
  }
  if (report > 0) tn20_puts("SD LBA0: 512 bytes, CRC OK (read only)\r\n");
  if (mbr[510] != 0x55 || mbr[511] != 0xaa) {
    if (report >= 0) tn20_puts("Invalid boot signature\r\n");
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
      if (report >= 0) tn20_puts("Volume read failed\r\n");
      return 0;
    }
    if (r != FR_OK || volume.fs_type != FS_FAT32 || volume.volbase != 0) continue;
    if (report > 0) {
      if (raw) tn20_puts("Superfloppy");
      else {
        tn20_puts("MBR p");
        number(i + 1);
      }
      tn20_puts(" FAT32 LBA=");
      number(base);
      tn20_puts(" sectors=");
      number(span);
      tn20_puts("\r\n");
    }
    return 1;
  }
  if (report >= 0) tn20_puts("No supported FAT32 volume\r\n");
  return 0;
}

static void printable(unsigned c) {
  tn20_putc(c >= 32 && c < 127 ? (char)c : '?');
}

static FRESULT list(const char *path) {
  DIR dir;
  FILINFO entry;
  FRESULT r = f_opendir(&dir, *path ? path : "/");
  if (r != FR_OK) return r;
  for (unsigned i = 0; ; ++i) {
    r = f_readdir(&dir, &entry);
    if (r != FR_OK || !entry.fname[0]) {
      if (!i && r == FR_OK) tn20_puts("(empty)\r\n");
      break;
    }
    if (i == 128) {
      tn20_puts("[listing limited to 128 entries]\r\n");
      break;
    }
    if (entry.fattrib & AM_DIR) tn20_puts("<DIR>");
    else number(entry.fsize);
    tn20_putc(' ');
    for (const char *p = entry.fname; *p; ++p) printable((uint8_t)*p);
    if (entry.altname[0]) {
      tn20_puts(" [");
      for (const char *p = entry.altname; *p; ++p) printable((uint8_t)*p);
      tn20_putc(']');
    }
    tn20_puts("\r\n");
  }
  f_closedir(&dir);
  return r;
}

static FRESULT cat(const char *path) {
  FIL file;
  uint8_t buf[512];
  FRESULT r = f_open(&file, path, FA_READ);
  if (r != FR_OK) return r;
  int newline = 0, cr = 0;
  for (unsigned i = 0; i < 16 && !f_eof(&file); ++i) {
    UINT n;
    r = f_read(&file, buf, sizeof buf, &n);
    if (r != FR_OK || !n) break;
    for (unsigned j = 0; j < n; ++j) {
      unsigned c = buf[j];
      newline = c == '\n' || c == '\r';
      if (newline) {
        if (!cr || c != '\n') tn20_puts("\r\n");
      } else if (c == '\t') tn20_putc('\t');
      else printable(c);
      cr = c == '\r';
    }
  }
  if (!newline) tn20_puts("\r\n");
  if (r == FR_OK && !f_eof(&file)) tn20_puts("[truncated at 8192 bytes]\r\n");
  f_close(&file);
  return r;
}

void fs_command(enum action op, const char *path) {
  if (op == SHOW && !*path) {
    tn20_puts("Usage: cat PATH\r\n");
    return;
  }
  if (!mount_card(op == PROBE) || op == PROBE) return;
  FRESULT r = op == LIST ? list(path) : cat(path);
  if (r == FR_NO_FILE || r == FR_NO_PATH) tn20_puts("Not found\r\n");
  else if (r == FR_INVALID_NAME) tn20_puts("Invalid path\r\n");
  else if (r != FR_OK) tn20_puts("Filesystem read failed\r\n");
}

// Stage the whole ELF before validation. No open file survives application entry.
int fs_read_image(const char *path, uint8_t *buf, uint32_t limit, uint32_t *size) {
  FIL file;
  if (!mount_card(0)) return 0;
  FRESULT r = f_open(&file, path, FA_READ);
  if (r != FR_OK) {
    tn20_puts(r == FR_NO_FILE || r == FR_NO_PATH ? "Not found\r\n" : "Cannot open ELF\r\n");
    return 0;
  }
  *size = f_size(&file);
  if (*size > limit) {
    f_close(&file);
    tn20_puts("ELF exceeds 128 KiB\r\n");
    return 0;
  }
  budget = 512;
  UINT got = 0;
  r = f_read(&file, buf, *size, &got);
  f_close(&file);
  if (r != FR_OK || got != *size) {
    tn20_puts("ELF read failed\r\n");
    return 0;
  }
  return 1;
}

// All open descriptions share one mount. Remounting invalidates FatFs objects.
struct handle {
  unsigned type;
  uint32_t pos;
  union { FIL file; DIR dir; } obj;
};

static struct handle files[4];
static unsigned open_count;

int fs_active(unsigned fd) {
  return fd >= 3 && fd < 7 && files[fd - 3].type;
}

static int fs_error(FRESULT r) {
  if (r == FR_NO_FILE || r == FR_NO_PATH) return -2;
  if (r == FR_INVALID_NAME) return -22;
  return -5;
}

int fs_stat(const char *path, struct xos_stat *st) {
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

int fs_open(const char *path, int directory) {
  unsigned fd = 3;
  while (fs_active(fd)) ++fd;
  if (fd == 7) return -24;
  struct xos_stat st;
  int rc = fs_stat(path, &st);
  if (rc) return rc;
  if (directory && st.type != XOS_DT_DIR) return -20;
  if (!directory && st.type == XOS_DT_DIR) return -21;
  struct handle *h = &files[fd - 3];
  budget = 256;
  FRESULT r = directory ? f_opendir(&h->obj.dir, path) : f_open(&h->obj.file, path, FA_READ);
  if (r != FR_OK) return fs_error(r);
  h->type = st.type;
  h->pos = 0;
  ++open_count;
  return (int)fd;
}

int fs_getdents(unsigned fd, struct xos_dirent *ent) {
  if (!fs_active(fd)) return -9;
  struct handle *h = &files[fd - 3];
  if (h->type != XOS_DT_DIR) return -20;
  FILINFO info;
  budget = 64;
  FRESULT r = f_readdir(&h->obj.dir, &info);
  if (r != FR_OK) return fs_error(r);
  if (!info.fname[0]) return 0;
  memset(ent, 0, sizeof *ent);
  ent->type = (info.fattrib & AM_DIR) ? XOS_DT_DIR : XOS_DT_REG;
  for (unsigned i = 0; i + 1 < sizeof ent->name && info.fname[i]; ++i)
    ent->name[i] = info.fname[i];
  return sizeof *ent;
}

int fs_lseek(unsigned fd, int offset, unsigned whence) {
  if (!fs_active(fd)) return -9;
  struct handle *h = &files[fd - 3];
  if (h->type != XOS_DT_REG) return -29;
  if (whence > 2) return -22;
  uint32_t start = whence == 0 ? 0 : whence == 1 ? h->pos : f_size(&h->obj.file);
  if (offset < 0 && 0u - (uint32_t)offset > start) return -22;
  uint32_t next = start + (uint32_t)offset;
  if ((offset > 0 && next < start) || next > INT32_MAX) return -75;
  // FatFs clips read-only seeks at EOF. Keep the logical position independently.
  h->pos = next;
  return (int)next;
}

int fs_read(unsigned fd, void *buf, unsigned count) {
  if (!fs_active(fd)) return -9;
  struct handle *h = &files[fd - 3];
  if (h->type != XOS_DT_REG) return -21;
  FIL *file = &h->obj.file;
  if (h->pos >= f_size(file)) return 0;
  if (count > 4096) count = 4096;
  budget = 256;
  if (f_tell(file) != h->pos &&
      (f_lseek(file, h->pos) != FR_OK || f_tell(file) != h->pos)) return -5;
  UINT got = 0;
  FRESULT r = f_read(file, buf, count, &got);
  h->pos += got;
  return r == FR_OK || got ? (int)got : -5;
}

int fs_close(unsigned fd) {
  if (!fs_active(fd)) return -9;
  struct handle *h = &files[fd - 3];
  FRESULT r = h->type == XOS_DT_DIR ? f_closedir(&h->obj.dir) : f_close(&h->obj.file);
  h->type = 0;
  --open_count;
  return r == FR_OK ? 0 : -5;
}

void fs_cleanup(void) {
  for (unsigned fd = 3; fd < 7; ++fd)
    if (fs_active(fd)) fs_close(fd);
}
