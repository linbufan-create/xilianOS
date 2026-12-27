// SPDX-License-Identifier: GPL-3.0-only
// Exercise the actual loader against a byte-stream port model.
#include <assert.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include "../boot/image.h"

static uint8_t flash[] = {
#include "../build/kernel.inc"
};
static uint8_t id[] = {11, 64, 23};
static unsigned mode, pos, limit = sizeof flash, polls;
static int absent;

static void tn20_out(unsigned port, unsigned cmd) {
  assert(port == 0x9c && cmd <= 2);
  if (cmd) {
    assert(!mode);
    pos = 0;
  }
  mode = cmd;
}

static int tn20_in(unsigned port) {
  if (absent) return 255;
  if (port == 0x9c) {
    if (!mode) return 0xa0;
    if (mode == 2 && pos == limit) {
      assert(++polls <= 1024);
      return 0xa2;
    }
    return 0xa3;
  }
  assert(port == 0x9d && mode);
  if (mode == 1) {
    assert(pos < sizeof id);
    return id[pos++];
  }
  assert(pos < limit);
  return flash[pos++];
}

#include "../boot/spi_image.h"

static uint8_t buf[XOS_MAX_KERNEL + 16];
static void reject(void) {
  polls = 0;
  assert(!load_spi(buf) && !mode);
}

int main(void) {
  assert(load_spi(buf) && !mode && pos == sizeof flash);
  assert(!memcmp(buf, flash, sizeof flash));
  absent = 1;
  reject();
  absent = 0;
  id[2]++;
  reject();
  id[2]--;
  for (unsigned i = 0; i < 16; ++i) {
    flash[i] ^= 128;
    reject();
    flash[i] ^= 128;
  }
  flash[16] ^= 1;
  reject();
  flash[16] ^= 1;
  limit = 15;
  reject();
  assert(polls == 1024);
  limit = sizeof flash - 1;
  reject();
  assert(polls == 1024);
  limit = sizeof flash;
  memset(flash + 8, 0, 4);
  reject();
  assert(pos == 16);
  memset(flash, 255, 16);
  reject();
  assert(pos == 16);
  puts("SPI IMAGE PASS");
  return 0;
}
