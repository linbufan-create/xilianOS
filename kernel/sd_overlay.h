// SPDX-License-Identifier: GPL-3.0-only
// All FatFs writes go to volatile storage. Only fs_publish may commit them.
// Scratch space is borrowed from the inactive application arena.
struct change {
  uint32_t sector;
  uint8_t data[512];
};
#define SLOTS 512
#ifdef XOS_HOST_SD
static struct change changes[SLOTS];
#else
#define changes ((struct change *)0x200000)
#endif
static int staging, changed, failed;

static int find_sector(uint32_t sector) {
  for (int i = 0; i < changed; ++i)
    if (changes[i].sector == sector) return i;
  return -1;
}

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
