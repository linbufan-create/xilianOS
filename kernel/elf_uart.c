// SPDX-License-Identifier: GPL-3.0-only
// ELF1 sends only hex so an interrupted transfer cannot inject shell lines.
// The sender waits for NEXT before each packet. No writes to the filesystem.
#include "app.h"
#include "elf32.h"
#include "tn20.h"

enum { BLOCK = 512 };
static uint8_t packet[2 * BLOCK];

static int receive(unsigned n) {
  unsigned errors = 0;
  for (unsigned i = 0; i < n; ++i) {
#ifdef XOS_PC
    // TCG can poll COM1 much faster than the board. Allow the host
    // sender to be descheduled between packets without losing sync.
    unsigned tries = 16777216;
#else
    unsigned tries = 262144;
#endif
    uint8_t status;
    do {
      if (!--tries) {
        tn20_puts(errors ? "ELF UART error\r\n" : "ELF timeout\r\n");
        return 0;
      }
      status = tn20_in(0x3fd);
      errors |= status & 0x1e;
    } while (!(status & 1));
    packet[i] = tn20_in(0x3f8);
  }
  if (errors) {
    tn20_puts("ELF UART error\r\n");
    return 0;
  }
  // Decode only after draining the FIFO. A packet is never a partial command.
  for (unsigned i = 0; i < n; ++i) {
    unsigned c = packet[i];
    if (c >= '0' && c <= '9') packet[i] = c - '0';
    else if (c >= 'A' && c <= 'F') packet[i] = c - 'A' + 10;
    else {
      tn20_puts("ELF invalid hex\r\n");
      return 0;
    }
  }
  return 1;
}

static uint32_t field(unsigned off) {
  uint32_t n = 0;
  for (unsigned i = 0; i < 8; ++i) n = (n << 4) | packet[off+i];
  return n;
}

int receive_elf(const uint8_t **image, uint32_t *size) {
  tn20_puts("XOS ELF1\r\n");
  if (!receive(16)) return 0;
  uint32_t length = field(0), expected = field(8);
  uint8_t *buf = (uint8_t *)(uintptr_t)elf32_stage(length);
  if (!buf || length < 52) {
    tn20_puts("Invalid ELF size\r\n");
    return 0;
  }
  uint32_t table[256];
  for (unsigned i = 0; i < 256; ++i) {
    uint32_t c = i;
    for (unsigned j = 0; j < 8; ++j)
      c = (c >> 1) ^ ((c & 1) ? 0xedb88320u : 0);
    table[i] = c;
  }
  uint32_t crc = 0xffffffffu;
  for (uint32_t pos = 0; pos < length; ) {
    unsigned n = length - pos;
    if (n > BLOCK) n = BLOCK;
    tn20_puts("NEXT\r\n");
    if (!receive(2 * n)) return 0;
    for (unsigned i = 0; i < n; ++i)
      buf[pos+i] = (packet[2*i] << 4) | packet[2*i+1];
    for (unsigned i = 0; i < n; ++i)
      crc = (crc >> 8) ^ table[(crc ^ buf[pos+i]) & 255];
    pos += n;
  }
  if (~crc != expected) {
    tn20_puts("ELF CRC mismatch\r\n");
    return 0;
  }
  *image = buf;
  *size = length;
  tn20_puts("ELF OK\r\n");
  return 1;
}
