// SPDX-License-Identifier: GPL-3.0-only
// All FatFs writes go to volatile storage. Only the create-only publisher
// may commit them. Scratch begins at 0x200000 in the idle app arena.
#if defined(XOS_HOST_SD) && !defined(XOS_ENV_STORAGE)
#define XOS_ENV_STORAGE
#endif
struct change {
  uint32_t sector;
  uint8_t data[512];
};
#ifdef XOS_ENV_STORAGE
#include "xenv.h"
// At most 1296 data sectors, two FAT sectors per cluster, root and FSInfo.
// The open-addressed index is at most half full, even on fragmented media.
// Scratch ends at 0x408000, below the application stack.
enum { SLOTS = 4096, BUCKETS = 2 * SLOTS };
_Static_assert(SLOTS >= 3 * ((XENV_LIMIT + 511) / 512) + 2, "SD overlay capacity");
#ifdef XOS_HOST_SD
static struct change changes[SLOTS];
static uint16_t buckets[BUCKETS];
#else
#define changes ((struct change *)0x200000)
#define buckets ((uint16_t *)(changes + SLOTS))
#endif
static int staging, changed, failed;

// A negative result encodes the vacant bucket for this sector.
static int find_sector(uint32_t sector) {
  int slot = sector & (BUCKETS - 1);
  while (buckets[slot]) {
    int i = buckets[slot] - 1;
    if (changes[i].sector == sector) return i;
    slot = (slot + 1) & (BUCKETS - 1);
  }
  return ~slot;
}
#else
// The 50 KiB recovery pROM has room only for the small linear overlay.
#define SLOTS 512
#define changes ((struct change *)0x200000)
static int staging, changed, failed;

static int find_sector(uint32_t sector) {
  for (int i = 0; i < changed; ++i)
    if (changes[i].sector == sector) return i;
  return -1;
}
#endif

DRESULT disk_write(BYTE drive, const BYTE *src, LBA_t sector, UINT count) {
  if (!staging || drive || !count || !sector || sector >= span || count > span - sector) {
    failed = 1;
    return RES_WRPRT;
  }
  while (count--) {
    int i = find_sector(sector);
    if (i < 0) {
      if (changed >= SLOTS) {
        failed = 1;
        return RES_ERROR;
      }
#ifdef XOS_ENV_STORAGE
      buckets[~i] = changed + 1;
#endif
      i = changed++;
      changes[i].sector = sector;
    }
    memcpy(changes[i].data, src, 512);
    src += 512;
    ++sector;
  }
  return RES_OK;
}

DRESULT disk_ioctl(BYTE drive, BYTE cmd, void *buf) {
  (void)buf;
  return !drive && cmd == CTRL_SYNC && !failed ? RES_OK : RES_ERROR;
}
