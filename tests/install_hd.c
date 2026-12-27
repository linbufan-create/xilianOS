// SPDX-License-Identifier: GPL-3.0-only
// Run both real XL33 guests with mock ports. Reject reads from A/B, erase,
// writes from the probe and WREN before a complete, verified blank scan.
#include <assert.h>
#include <stdio.h>
#include <string.h>
#include "tn20.h"
#include "../boot/hd_slot.h"

static uint8_t slot[HALF_SLOT];
static unsigned mode, pos, scans, reads, polls, enables, programmed, busy, wel;
static unsigned signature, cutoff, fail_scan, preflight, late, status_reads;
static int probe_only, wrong_id, inhibit, stuck, corrupt;
static const char *last;

void tn20_putc(char c) { (void)c; }
static void tn20_puts(const char *s) { last = s; }

void tn20_out(uint16_t port, uint8_t data) {
  if (port == NOR_DATA) {
    assert(!probe_only && mode == 0x12 && wel && programmed < HALF_SLOT);
    assert(slot[programmed] == 255);
    slot[programmed++] = data;
    if (!(programmed % 256)) {
      mode = wel = 0;
      busy = 2;
    }
    return;
  }
  assert(port == NOR_CMD && (!mode || !data));
  if (probe_only) assert(data == 0 || data == 1 || data == 3);
  if (data == 0x10) {
    assert(!busy && !wel && signature == 0xb4 && !wrong_id);
    assert(scans == 1 && reads == HALF_SLOT && status_reads >= 2);
    if (!enables)
      for (unsigned i = 0; i < HALF_SLOT; ++i) assert(slot[i] == 255);
    ++enables;
    if (!inhibit) wel = 1;
    return;
  }
  assert(data == 0 || data == 1 || data == 3 || data == 0x11 || (data == 0x12 && wel));
  if (data == 3) ++scans;
  if (data) pos = 0;
  mode = data;
}

uint8_t tn20_in(uint16_t port) {
  if (port == NOR_CMD) {
    if (!mode) return 0xa0;
    if (mode == 0x12) return 0xb3;
    if (mode == 3 && scans == fail_scan && pos == cutoff) {
      assert(++polls <= 1024);
      return 0xa2;
    }
    return 0xa3;
  }
  assert(port == NOR_DATA);
  if (!mode) return signature;
  if (mode == 1) {
    static const uint8_t id[] = {0x0b,0x40,0x17};
    assert(pos < sizeof id);
    return id[pos++] ^ wrong_id;
  }
  if (mode == 0x11) {
    mode = 0;
    ++status_reads;
    if (!enables) return scans ? late : preflight;
    if (busy) {
      if (!stuck) --busy;
      return 1;
    }
    return wel << 1;
  }
  assert(mode == 3 && pos < HALF_SLOT);
  ++reads;
  uint8_t value = slot[pos++];
  if (corrupt && scans == 2 && pos == HALF_SLOT) value ^= 1;
  return value;
}

#define main install_hd
#include "../boot/install_hd.c"
#undef main
#define main probe_hd
#include "spi_hd_slot.c"
#undef main

static void reset_mock(void) {
  memset(slot, 255, sizeof slot);
  mode = pos = scans = reads = polls = enables = programmed = busy = wel = 0;
  preflight = late = status_reads = fail_scan = cutoff = 0;
  wrong_id = inhibit = stuck = corrupt = 0;
  signature = 0xb4;
}

static void probe(const char *expected, unsigned count) {
  unsigned old = enables;
  reads = scans = polls = 0;
  probe_only = 1;
  last = NULL;
  assert(probe_hd() == (expected == NULL));
  assert(last && !strcmp(last, expected ? expected : "HD C mismatch\r\n"));
  assert(!mode && reads == count && enables == old);
  probe_only = 0;
}

static void refuse(void) {
  reads = scans = polls = status_reads = 0;
  unsigned old = enables;
  assert(install_hd() && !mode && enables == old);
}

int main(void) {
  reset_mock();
  signature = 255;
  probe("HD C EMPTY 131072\r\n", HALF_SLOT);
  refuse();
  signature = 0xb1;
  refuse();
  signature = 0xb4;
  wrong_id = 1;
  probe(NULL,0);
  refuse();
  wrong_id = 0;
  for (unsigned i = 0; i <= 16; ++i) {
    image[i] ^= 1;
    probe(NULL,0);
    refuse();
    image[i] ^= 1;
  }
  for (unsigned bits = 1; bits < 4; ++bits) {
    preflight = bits;
    refuse();
    assert(!reads);
    preflight = 0;
    late = bits;
    refuse();
    assert(reads == HALF_SLOT);
    late = 0;
  }
  for (unsigned i = 0; i < HALF_SLOT; i += HALF_SLOT-1) {
    slot[i] = 254;
    probe(NULL,HALF_SLOT);
    refuse();
    assert(reads == HALF_SLOT);
    slot[i] = 255;
  }
  fail_scan = 1;
  cutoff = HALF_SLOT-1;
  probe(NULL,cutoff);
  assert(polls == 1024);
  refuse();
  assert(polls == 1024);

  reset_mock();
  inhibit = 1;
  assert(install_hd() && enables == 1 && !programmed);
  reset_mock();
  stuck = 1;
  assert(install_hd() && enables == 1 && programmed == 256 && status_reads == 4099);
  reset_mock();
  fail_scan = 2;
  cutoff = HALF_SLOT-1;
  assert(install_hd() && scans == 2 && reads == 2*HALF_SLOT-1 && polls == 1024);
  reset_mock();
  corrupt = 1;
  assert(install_hd() && scans == 2 && reads == 2*HALF_SLOT);

  reset_mock();
  assert(!install_hd() && !mode && !busy && !wel);
  assert(!strcmp(last, "HD INSTALL MATCH 131072\r\n"));
  assert(scans == 2 && reads == 2*HALF_SLOT);
  assert(enables == (sizeof image + 255) / 256 && programmed == enables*256);
  assert(!memcmp(slot,image,sizeof image));
  for (unsigned i = sizeof image; i < HALF_SLOT; ++i) assert(slot[i] == 255);
  probe("HD C MATCH 131072\r\n",HALF_SLOT);
  refuse();
  slot[HALF_SLOT-1] ^= 1;
  probe(NULL,HALF_SLOT);
  refuse();
  printf("HD INSTALL HOST PASS: %u pages, guards, timeouts and full readback\n", enables);
  return 0;
}
