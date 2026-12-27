// SPDX-License-Identifier: GPL-3.0-only
// Exercise the production boot selector and upper installer against mock ports.
// Restrict NOR programming to sequential pages in a model of the upper half.
#include <assert.h>
#include <stdio.h>
#include <stdint.h>
#include <string.h>
#include "tn20.h"
#include "../boot/spi.h"
static uint8_t contents[NOR_SIZE], work[NOR_SIZE + 2];
static unsigned mode, pos, programmed, polls, write_enable, busy;
static int rx, upper = 1, lock, wrong_id;
static unsigned cutoff = NOR_SIZE;

void tn20_putc(char c) { (void)c; }
static void tn20_puts(const char *s) { (void)s; }

void tn20_out(uint16_t port, uint8_t data) {
  if (port == NOR_DATA) {
    assert(mode == 0x12 && upper && write_enable && programmed < HALF_SLOT);
    assert(contents[HALF_SLOT+programmed] == 255);
    contents[HALF_SLOT+programmed++] = data;
    if (programmed % 256 == 0) {
      write_enable = mode = 0;
      busy = 2;
    }
    return;
  }
  assert(port == NOR_CMD && (!mode || !data));
  if (data == 0x10) {
    assert(upper && !busy && !write_enable);
    if (!lock) write_enable = 1;
    return;
  }
  assert(data <= 2 || data == 0x11 || (data == 0x12 && write_enable));
  if (data) pos = 0;
  mode = data;
}

uint8_t tn20_in(uint16_t port) {
  if (port == 0x3fd) return !!rx;
  if (port == 0x3f8) {
    int c = rx;
    rx = 0;
    return (uint8_t)c;
  }
  if (port == NOR_CMD) {
    if (!mode) return 0xa0;
    if (mode == 0x12) return 0xb3;
    if (mode == 2 && pos == cutoff) {
      assert(++polls <= 1024);
      return 0xa2;
    }
    return 0xa3;
  }
  assert(port == NOR_DATA);
  if (!mode) return upper ? 0xb1 : 255;
  if (mode == 0x11) {
    mode = 0;
    if (busy) { --busy; return 1; }
    return write_enable << 1;
  }
  if (mode == 1) {
    static const uint8_t id[] = {0x0b,0x40,0x17};
    assert(pos < sizeof id);
    return id[pos++] ^ wrong_id;
  }
  assert(mode == 2 && pos < cutoff);
  return contents[pos++];
}

#define main install_image
#include "../boot/install_pair.c"
#undef main
#include "../boot/pair_image.h"

static void expect(enum boot_source expected, int key) {
  memset(work, 0xcd, sizeof work);
  rx = key;
  polls = 0;
  assert(load_pair(work + 1) == expected && !mode);
  if (expected == BOOT_A) assert(!memcmp(work + 1, recovery, sizeof recovery));
  if (expected == BOOT_B) assert(!memcmp(work + 1, image, sizeof image));
  assert(work[0] == 0xcd && work[sizeof work-1] == 0xcd);
}

int main(void) {
  memset(contents, 255, sizeof contents);
  expect(BOOT_SD,0);
  assert(install_image() && !programmed);
  memcpy(contents, recovery, sizeof recovery);
  expect(BOOT_A,0);
  expect(BOOT_SD,'S');
  expect(BOOT_UART,'U');
  upper = 0;
  assert(install_image() && !programmed);
  upper = 1;
  contents[HALF_SLOT-1] ^= 1;
  if (sizeof recovery == HALF_SLOT) expect(BOOT_SD,0);
  assert(install_image() && !programmed);
  contents[HALF_SLOT-1] ^= 1;
  contents[NOR_SIZE-1] = 1;
  assert(install_image() && !programmed);
  contents[NOR_SIZE-1] = 255;
  lock = 1;
  assert(install_image() && !programmed);
  lock = 0;
  assert(!install_image());
  assert(programmed == ((sizeof image + 255) & ~255u));
  unsigned pages = programmed;
  assert(install_image() && programmed == pages);
  expect(BOOT_B,0);
  expect(BOOT_A,'A');
  expect(BOOT_UART,'U');
  expect(BOOT_SD,'S');
  expect(BOOT_B,'?');
  for (unsigned i = 0; i < 16; ++i) {
    contents[HALF_SLOT+i] ^= 128;
    expect(BOOT_A,0);
    contents[HALF_SLOT+i] ^= 128;
  }
  contents[HALF_SLOT+16] ^= 1;
  expect(BOOT_A,0);
  contents[16] ^= 1;
  expect(BOOT_SD,0);
  expect(BOOT_UART,'A');
  contents[HALF_SLOT+16] ^= 1;
  expect(BOOT_B,0);
  contents[16] ^= 1;
  wrong_id = 1;
  expect(BOOT_SD,0);
  wrong_id = 0;
  cutoff = 127;
  expect(BOOT_SD,0);
  assert(polls == 1024);
  cutoff = HALF_SLOT + sizeof image - 1;
  expect(BOOT_A,0);
  assert(polls == 1024);
  cutoff = NOR_SIZE;
  for (unsigned i = 0; i < sizeof image; i += 256) {
    memset(contents + HALF_SLOT, 255, HALF_SLOT);
    memcpy(contents + HALF_SLOT, image, i);
    // A partially written payload can only boot if the erased suffix
    // is already byte-identical, including any trailing 0xff bytes.
    expect(!memcmp(contents+HALF_SLOT, image, sizeof image) ? BOOT_B : BOOT_A,0);
  }
  printf("SPI PAIR PASS: %u page boundaries, two CRCs, overrides and write guards\n", pages/256);
  return 0;
}
