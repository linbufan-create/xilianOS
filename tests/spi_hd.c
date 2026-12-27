// SPDX-License-Identifier: GPL-3.0-only
// Production HD selector against a read-only NOR and UART model.
#include <assert.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include "tn20.h"
#include "../boot/image.h"
#include "../boot/hd_image.h"

static uint8_t slots[3 * HALF_SLOT], work[2 * HALF_SLOT + 2];
static unsigned mode, pos, key, key_at, pair_reads, c_reads, c_bytes, polls;
static unsigned c_stop = HALF_SLOT, ab_stop = NOR_SIZE, fail_pair;
static int wrong_id, no_c;

void tn20_out(uint16_t port, uint8_t command) {
  assert(port == NOR_CMD && command <= 3);
  assert(!mode || command == 0);
  mode = command;
  pos = 0;
  if (mode == 2) ++pair_reads;
  if (mode == 3) {
    ++c_reads;
    if (no_c) mode = 0;
  }
}

uint8_t tn20_in(uint16_t port) {
  if (port == 0x3fd) {
    assert(pair_reads == 1 && mode == 2 && pos <= HALF_SLOT);
    return key && pos >= key_at;
  }
  if (port == 0x3f8) {
    uint8_t received = key;
    assert(key && pos >= key_at);
    key = 0;
    return received;
  }
  if (port == NOR_CMD) {
    if (!mode) return 0xa0;
    if ((mode == 3 && pos == c_stop) ||
        (mode == 2 && pos == ab_stop && (!fail_pair || pair_reads == fail_pair))) {
      assert(++polls <= 2048);
      return 0xa2;
    }
    return 0xa3;
  }
  assert(port == NOR_DATA && mode);
  if (mode == 1) {
    static const uint8_t id[] = {0x0b,0x40,0x17};
    assert(pos < sizeof id);
    if (pos + 1 == sizeof id) mode = 0;
    return id[pos++] ^ wrong_id;
  }
  unsigned offset = mode == 3 ? NOR_SIZE : 0;
  unsigned length = mode == 3 ? HALF_SLOT : NOR_SIZE;
  assert(pos < length);
  if (mode == 3) ++c_bytes;
  if (pos + 1 == length) mode = 0;
  return slots[offset + pos++];
}

static void word(uint8_t *dst, uint32_t value) {
  for (unsigned i = 0; i < 4; ++i) dst[i] = value >> (8*i);
}

// Independent IEEE CRC32 vectors for 1 and 131056 copies of A, B or C.
static void images(unsigned n) {
  static const uint32_t small[] = {0xd3d99e8b,0x4ad0cf31,0x3dd7ffa7};
  static const uint32_t large[] = {0xc20edd23,0x4b6d2034,0x33b38b39};
  assert(n == 1 || n == HALF_SLOT - 16);
  memset(slots,0xff,sizeof slots);
  for (unsigned i = 0; i < 3; ++i) {
    uint8_t *p = slots + i*HALF_SLOT;
    memcpy(p,"XOS1",4);
    word(p+4,0x2000);
    word(p+8,n);
    word(p+12,n == 1 ? small[i] : large[i]);
    memset(p+16,'A'+i,n);
  }
}

static void expect(enum hd_source source, int input) {
  memset(work,0xcd,sizeof work);
  key = input;
  polls = pair_reads = c_reads = c_bytes = 0;
  assert(load_hd(work+1) == source && !mode);
  assert(work[0] == 0xcd && work[sizeof work-1] == 0xcd);
  assert(pair_reads <= 2 && c_reads <= 1);
  if (input == 'A' || input == 'B' || input == 'U' || input == 'S')
    assert(!c_reads && pair_reads == 1 && !key);
  if (source == HD_A || source == HD_B || source == HD_C) {
    const uint8_t *expected = slots + (source == HD_C ? NOR_SIZE : source == HD_B ? HALF_SLOT : 0);
    unsigned size = image_word(expected+8) + 16;
    assert(size <= HALF_SLOT && !memcmp(work+1,expected,size));
    if (source == HD_C) assert(c_bytes == size && pair_reads == 1);
  }
}

int main(void) {
  assert(HALF_SLOT == 131072 && NOR_SIZE == 262144);
  images(1);
  expect(HD_C,0);
  expect(HD_C,'?');
  expect(HD_A,'A');
  expect(HD_B,'B');
  expect(HD_SD,'S');
  expect(HD_UART,'U');
  key_at = HALF_SLOT;
  expect(HD_B,'B');
  expect(HD_A,'A');
  key_at = 0;
  wrong_id = 1;
  expect(HD_SD,0);
  assert(!pair_reads && !c_reads);
  wrong_id = 0;
  no_c = 1;
  expect(HD_B,0);
  no_c = 0;
  // Each byte in the header and payload is significant.
  for (unsigned i = 0; i < 17; ++i) {
    slots[NOR_SIZE+i] ^= 0x80;
    expect(HD_B,0);
    slots[NOR_SIZE+i] ^= 0x80;
  }
  word(slots+NOR_SIZE+8,0);
  expect(HD_B,0);
  assert(c_bytes == 16);
  word(slots+NOR_SIZE+8,HALF_SLOT-15);
  expect(HD_B,0);
  assert(c_bytes == 16);
  word(slots+NOR_SIZE+8,0xffffffffu);
  expect(HD_B,0);
  assert(c_bytes == 16);
  images(HALF_SLOT-16);
  expect(HD_C,0);
  expect(HD_B,'B');
  expect(HD_A,'A');
  slots[NOR_SIZE-1] ^= 1;
  expect(HD_UART,'B');
  expect(HD_C,0);
  slots[sizeof slots-1] ^= 1;
  expect(HD_A,0);
  slots[HALF_SLOT-1] ^= 1;
  expect(HD_SD,0);
  expect(HD_UART,'A');
  // Failed reads, including a stale but complete A backup on the second
  // pass through command 2. A requested source must not silently change.
  images(HALF_SLOT-16);
  c_stop = HALF_SLOT-1;
  expect(HD_B,0);
  assert(polls == 1024);
  c_stop = HALF_SLOT;
  ab_stop = 600;
  fail_pair = 1;
  expect(HD_C,0);
  assert(polls == 1024);
  expect(HD_UART,'A');
  expect(HD_UART,'B');
  slots[NOR_SIZE+16] ^= 1;
  expect(HD_B,0);
  fail_pair = 2;
  expect(HD_A,0);
  fail_pair = 0;
  expect(HD_SD,0);
  assert(polls == 2048);
  ab_stop = NOR_SIZE-1;
  expect(HD_A,0);
  expect(HD_UART,'B');
  puts("SPI HD PASS: C/B/A/SD selection, forced sources, CRC, bounds, timeouts");
  return 0;
}
