// SPDX-License-Identifier: GPL-3.0-only
// Included by fs.c. Create one new uppercase 8.3 file in the first root cluster.
// Reject directory growth, dirty volumes, overwrites and unmirrored changes.
#ifdef XOS_NO_MEDIA_WRITE
int fs_publish(const char *name, const uint8_t *data, unsigned size) {
  (void)name; (void)data; (void)size;
  return -30;
}
int fs_publish_env(const char *name, const uint8_t *data, unsigned size) {
  return fs_publish(name, data, size);
}
#else
#ifndef XOS_HOST_SD
#include "sd_write.h"
static int writable_media(void) {
  uint8_t csd[16];
  if (tn20_in(0x97) != 0xc7 || sd_cmd(9) || sd_data(csd, 16)) {
    sd_release();
    return 0;
  }
  sd_release();
  unsigned units = (((csd[7] & 63u) << 16) | (csd[8] << 8) | csd[9]) + 1;
  return (csd[0] >> 6) == 1 && !(csd[14] & 0x30) && ((base + span - 1) >> 10) < units;
}
#endif

static int short_name(const char *s) {
  unsigned part = 0, ext = 0;
  while (*s) {
    char c = *s++;
    if (c == '.' && !ext && part) {
      ext = 1;
      part = 0;
    } else {
      if (!(c >= 'A' && c <= 'Z') && !(c >= '0' && c <= '9') && c != '_') return 0;
      if (++part > (ext ? 3u : 8u)) return 0;
    }
  }
  return part != 0;
}

static int geometry(void) {
  uint8_t b[512];
  if (!base || !writable_media() || sd_read_block(base, b)) return 0;
  if (volume.n_fats != 2 || volume.dirbase != 2 || volume.fatbase < 2 ||
      b[40] & 128 || b[42] || b[43] || le32(b + 32) != span ||
      volume.database >= span || volume.fsize > (span - volume.fatbase) / 2 ||
      volume.database != volume.fatbase + 2 * volume.fsize ||
      volume.n_fatent - 2 > (span - volume.database) / volume.csize) return 0;
  if (sd_read_block(base + volume.fatbase, b) || (b[7] & 12) != 12 ||
      (le32(b + 8) & 0x0fffffff) < 0x0ffffff8) return 0;
  // Force a fresh allocation scan. Do not trust a stale free-count hint.
  volume.last_clst = volume.free_clst = 0xffffffff;
  return 1;
}

static int preflight(unsigned dir, unsigned offset, unsigned first, unsigned size) {
  uint8_t old[512], mirror[512];
  unsigned fat = volume.fatbase, second = fat + volume.fsize;
  unsigned root = volume.database, cluster = first, entries = 0, data = 0;
  if (dir < root || dir >= root + volume.csize || offset > 480 || (offset & 31)) return 0;
  int d = find_sector(dir);
  if (d < 0 || sd_read_block(base + dir, old) || (old[offset] && old[offset] != 0xe5)) return 0;
  if (memcmp(changes[d].data, old, offset) ||
      memcmp(changes[d].data + offset + 32, old + offset + 32, 480 - offset)) return 0;
  for (int i = 0; i < changed; ++i) {
    unsigned s = changes[i].sector;
    if (s == dir) continue;
    if (s == 1) {
      // Only invalidate the two advisory FSInfo hints. Preserve reserved bytes.
      if (sd_read_block(base + 1, old) || le32(old) != 0x41615252 ||
          le32(old + 484) != 0x61417272 || le32(old + 508) != 0xaa550000) return 0;
      memcpy(changes[i].data, old, 512);
      memset(changes[i].data + 488, 255, 8);
    } else if (s < fat) return 0;
    else if (s < second) {
      int m = find_sector(s + volume.fsize);
      if (m < 0 || memcmp(changes[m].data, changes[i].data, 512) ||
          sd_read_block(base + s, old) || sd_read_block(base + s + volume.fsize, mirror) ||
          memcmp(old, mirror, 512)) return 0;
      for (unsigned k = 0; k < 512; k += 4) {
        if (le32(old + k) == le32(changes[i].data + k)) continue;
        if (le32(old + k) & 0x0fffffff) return 0;
        ++entries;
      }
    } else if (s < root) {
      if (find_sector(s - volume.fsize) < 0) return 0;
    } else ++data;
  }
  // Every data sector must belong to the newly allocated chain.
  unsigned sectors = (size + 511) / 512;
  if (data != sectors) return 0;
  while (sectors) {
    if (!entries || cluster < 3 || cluster >= volume.n_fatent) return 0;
    unsigned start = root + (cluster - 2) * volume.csize;
    for (unsigned j = 0; j < volume.csize && sectors; ++j, --sectors)
      if (find_sector(start + j) < 0) return 0;
    int f = find_sector(fat + cluster / 128);
    if (f < 0) return 0;
    cluster = le32(changes[f].data + (cluster % 128) * 4) & 0x0fffffff;
    --entries;
  }
  return !entries && cluster >= 0x0ffffff8;
}

static int commit(unsigned dir) {
  uint8_t check[512];
  // Data, secondary FAT, primary FAT, hints, directory entry last.
  for (int pass = 0; pass < 5; ++pass) {
    for (int i = 0; i < changed; ++i) {
      unsigned s = changes[i].sector;
      int group = s == dir ? 4 : s == 1 ? 3 : s >= volume.database ? 0 :
                  s >= volume.fatbase + volume.fsize ? 1 : 2;
      if (group != pass) continue;
      if (sd_write_block(base + s, changes[i].data) ||
          sd_read_block(base + s, check) || memcmp(check, changes[i].data, 512)) return 0;
    }
  }
  return 1;
}

static int matches(const char *name, const uint8_t *data, unsigned size) {
  FIL f;
  uint8_t buf[512];
  UINT n;
#ifdef XOS_ENV_STORAGE
  // A snapshot can need 1296 sectors and just as many FAT lookups.
  budget = 4096;
#else
  budget = 2048;
#endif
  if (f_open(&f, name, FA_READ) != FR_OK) return 0;
  int ok = f_size(&f) == size;
  for (unsigned pos = 0; ok && pos < size; pos += n) {
    n = 0;
    ok = f_read(&f, buf, sizeof buf, &n) == FR_OK && n && !memcmp(buf, data + pos, n);
  }
  return f_close(&f) == FR_OK && ok;
}

static int uncertain;
#ifdef XOS_ENV_STORAGE
static int publish(const char *name, const uint8_t *data, unsigned size, unsigned limit) {
#else
int fs_publish(const char *name, const uint8_t *data, unsigned size) {
  const unsigned limit = 0x30010u;
#endif
  if (uncertain) return -84;
  if (!short_name(name) || !size || size > limit) return -22;
  if (open_count) return -16;
  if (!mount_card(-1) || !geometry()) return -30;
  FIL f;
  UINT n = 0;
  changed = failed = 0;
#ifdef XOS_ENV_STORAGE
  memset(buckets, 0, BUCKETS * sizeof *buckets);
#endif
  staging = 1;
  budget = 4096;
  FRESULT r = f_open(&f, name, FA_CREATE_NEW | FA_WRITE);
  if (r != FR_OK) {
    staging = 0;
    return r == FR_EXIST ? -17 : -5;
  }
  unsigned dir = f.dir_sect, offset = f.dir_ptr - volume.win;
  int ok = f_write(&f, data, size, &n) == FR_OK && n == size && f_sync(&f) == FR_OK;
  unsigned first = f.obj.sclust;
  ok = f_close(&f) == FR_OK && ok && !failed && matches(name, data, size);
  staging = 0;
  if (!ok || !preflight(dir, offset, first, size)) return -5;
  if (!commit(dir) || !mount_card(-1) || !matches(name, data, size)) {
    uncertain = 1;
    return -84;
  }
  return 0;
}

#ifdef XOS_ENV_STORAGE
int fs_publish(const char *name, const uint8_t *data, unsigned size) {
  return publish(name, data, size, 0x30010u);
}

// Only the environment snapshot writer may use the larger transfer limit.
int fs_publish_env(const char *name, const uint8_t *data, unsigned size) {
  static const char pattern[] = "XAUR0000.ENV";
  for (unsigned i = 0; i < sizeof pattern; ++i) {
    if (i >= 4 && i < 8) {
      if (name[i] < '0' || name[i] > '9') return -22;
    } else if (name[i] != pattern[i]) return -22;
  }
  return publish(name, data, size, XENV_LIMIT);
}
#endif
#endif
