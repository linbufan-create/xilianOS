// SPDX-License-Identifier: GPL-3.0-only
// Host tests use the production loader with an ordinary byte array as SDRAM.
#include <assert.h>
#include <stdio.h>
#include <string.h>
#include "../kernel/elf32.h"

static const uint8_t original[] = {
#include "../build/demo.inc"
};
static uint8_t image[sizeof original];
static uint8_t arena[APP_LIMIT - APP_BASE];
static uint32_t entry, end;

static void word(unsigned off, uint32_t value) {
  memcpy(image + off, &value, sizeof value);
}

static void reject(unsigned off, uint32_t value) {
  memcpy(image, original, sizeof image);
  word(off, value);
  entry = 123;
  assert(elf32_load(image, sizeof image, arena, &entry, &end) != NULL);
  assert(entry == 0);
  // An invalid second segment must not cause the first to be installed.
  assert(arena[0] == 0xa5 && arena[4096] == 0xa5);
}

int main(void) {
  memset(arena, 0xa5, sizeof arena);
  for (unsigned i = 0; i < 52; ++i)
    assert(elf32_load(original, i, arena, &entry, &end) != NULL);
  reject(0, 0);
  reject(4, 0x00010102); // ELF64
  reject(4, 0x00010201); // wrong endianness
  reject(16, 0x00030003); // ET_DYN
  reject(16, 0x003e0002); // wrong machine
  reject(24, APP_BASE + 4096); // entry in data
  reject(28, 0xfffffff0);
  reject(44, 17);
  // HELLO.ELF has program headers at 52 and 84.
  reject(84, 2); // dynamic
  reject(84, 3); // interpreter
  reject(84, 7); // TLS
  reject(88, 0xfffffff0);
  reject(92, APP_BASE); // overlap
  reject(92, APP_LIMIT); // stack
  reject(92, 0xfffff000);
  reject(92, APP_BASE + 4097);
  reject(100, 9); // filesz > memsz
  reject(104, 0xffffffff);
  reject(112, 3);
  reject(60, 0x2000); // kernel
  assert(!elf32_load(original, sizeof original, arena, &entry, &end));
  assert(end == APP_BASE + 4104);
  assert(entry >= APP_BASE && entry < APP_BASE + 4096);
  assert(!memcmp(arena, original, 116));
  assert(!memcmp(arena + 4096, original + 4096, 4));
  assert(!memcmp(arena + 4100, "\0\0\0\0", 4) && arena[4104] == 0xa5);
  memcpy(image, original, sizeof image);
  word(32, 0);
  word(44, 2);
  word(48, 0);
  assert(!elf32_load(image, sizeof image, arena, &entry, &end));
  puts("XILIANOS ELF32 HOST PASS");
  return 0;
}
