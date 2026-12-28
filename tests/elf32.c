// SPDX-License-Identifier: GPL-3.0-only
// Host tests use the production loader with an ordinary byte array as SDRAM.
#include <assert.h>
#include <stdio.h>
#include <string.h>
#include "../kernel/elf32.h"
#include "../kernel/linux_memory.h"
#include "../kernel/linux_stack.h"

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

static uint32_t page[LINUX_PAGE_SIZE / 4];

static const char *string_at(uint32_t addr) {
  assert(addr >= LINUX_STACK_PAGE && addr < LINUX_STACK_PAGE + LINUX_PAGE_SIZE);
  return (const char *)page + (addr - LINUX_STACK_PAGE);
}

static void test_startup(void) {
  struct elf32_info info;
  memcpy(image, original, sizeof image);
  // Offset 53 excludes the first byte of the program table, not the entry.
  word(56, 53);
  word(60, APP_BASE + 53);
  uint32_t n;
  memcpy(&n, original + 68, 4);
  word(68, n - 53);
  word(72, n - 53);
  assert(!strcmp(elf32_prepare(image, sizeof image, arena, &info, 1),
                 "Linux requires mapped ELF program headers"));
  assert(!info.entry && arena[53] == 0xa5 && arena[4096] == 0xa5);
  assert(!elf32_prepare(image, sizeof image, arena, &info, 0));
  assert(!info.phdr);
  assert(!elf32_prepare(original, sizeof original, arena, &info, 1));
  assert(info.phdr == APP_BASE + 52 && info.phnum == 2);

  const char *argv[] = {"program", "", "two words", "a", "b", "c", "d", "e"};
  uint32_t sp = linux_stack(page, &info, 8, argv, NULL);
  assert(sp >= LINUX_STACK_PAGE && !(sp & 15));
  unsigned k = (sp - LINUX_STACK_PAGE) / 4;
  assert(page[k++] == 8);
  for (int i = 0; i < 8; ++i) assert(!strcmp(string_at(page[k++]), argv[i]));
  assert(!page[k++]);
#ifdef XOS_PC
  assert(!strcmp(string_at(page[k++]), "PATH=/ram/bin:/ram"));
  assert(!strcmp(string_at(page[k++]), "HOME=/ram"));
#else
  assert(!strcmp(string_at(page[k++]), "PATH=/ram:/sd"));
  assert(!strcmp(string_at(page[k++]), "HOME=/"));
#endif
  assert(!strcmp(string_at(page[k++]), "LANG=C"));
  assert(!page[k++]);
  unsigned mask = 0;
  while (page[k]) {
    unsigned tag = page[k++], value = page[k++];
    assert(tag < 32 && !(mask & (1u << tag)));
    mask |= 1u << tag;
    switch (tag) {
      case 3: assert(value == APP_BASE + 52); break;
      case 4: assert(value == 32); break;
      case 5: assert(value == 2); break;
      case 6: assert(value == 4096); break;
      case 9: assert(value == info.entry); break;
      case 15: assert(!strcmp(string_at(value), "i386")); break;
      case 31: assert(!strcmp(string_at(value), argv[0])); break;
    }
  }
  assert(!page[k + 1] && (mask & 0x80008278u) == 0x80008278u);
  // Named package launch keeps the user's short name as argv[0].
  sp = linux_stack(page, &info, 1, argv, "/ram/bin/program");
  assert(sp >= LINUX_STACK_PAGE && !(sp & 15));
  k = (sp - LINUX_STACK_PAGE) / 4;
  assert(page[k] == 1 && !strcmp(string_at(page[k+1]), "program"));
  k += 7; // argc, argv[0], NULL, three environment strings, NULL
  while (page[k] && page[k] != 31) k += 2;
  assert(page[k] == 31 && !strcmp(string_at(page[k+1]), "/ram/bin/program"));
  assert(!linux_stack(page, &info, 0, argv, NULL));
  assert(!linux_stack(page, &info, 9, argv, NULL));
  struct linux_initial plan;
  const char *args[16], *env[16];
  for (unsigned i = 0; i < 16; i++) {
    args[i] = i & 1 ? "a" : "b";
    env[i] = i & 1 ? "X=" : "Y=two words";
  }
  assert(linux_stack_plan(&plan, page, 16, args, 16, env, "./program"));
  assert(!(plan.sp & 15) && plan.sp >= LINUX_STACK_PAGE);
  k = (plan.sp - LINUX_STACK_PAGE) / 4;
  assert(page[k++] == 16);
  for (int i = 0; i < 16; i++) assert(!strcmp(string_at(page[k++]), args[i]));
  assert(!page[k++]);
  for (int i = 0; i < 16; i++) assert(!strcmp(string_at(page[k++]), env[i]));
  assert(!page[k++] && page+k == plan.aux);
  assert(page[k] == 3 && !page[k+1]);
  linux_stack_bind(&plan, &info);
  assert(page[k+1] == info.phdr && page[k+5] == info.phnum && page[k+13] == info.entry);
  assert(!linux_stack_plan(&plan, page, 17, args, 0, NULL, "./program"));
  assert(!linux_stack_plan(&plan, page, 1, args, 17, env, "./program"));
  assert(linux_stack_plan(&plan, page, 1, args, 0, NULL, "./program"));
  char huge[4097];
  memset(huge, 'x', sizeof huge);
  huge[4096] = 0;
  argv[0] = huge;
  assert(!linux_stack(page, &info, 1, argv, NULL));
  puts("XILIANOS LINUX STACK HOST PASS");
}

static void test_staging(void) {
  // A valid child file must not reach the parent even through BSS.
  struct elf32_info info;
  memcpy(image, original, sizeof image);
  unsigned bytes = LINUX_SAVE_BASE - APP_BASE;
  memset(arena, 0xa5, bytes + 1);
  word(104, bytes - 4096 + 1);
  assert(elf32_prepare_below(image, sizeof image, arena, &info, ELF32_LINUX, LINUX_SAVE_BASE));
  assert(!info.entry && arena[0] == 0xa5 && arena[4096] == 0xa5 && arena[bytes] == 0xa5);
  word(104, bytes - 4096);
  assert(!elf32_prepare_below(image, sizeof image, arena, &info, ELF32_LINUX, LINUX_SAVE_BASE));
  assert(info.end == LINUX_SAVE_BASE && !arena[bytes-1] && arena[bytes] == 0xa5);

  assert(elf32_stage(ELF_STAGE_BYTES) == FILE_BASE);
  assert(elf32_stage(ELF_STAGE_BYTES + 1) == APP_LIMIT - ELF_STAGE_BYTES - 16);
  assert(elf32_stage(ELF_FILE_LIMIT) == APP_LIMIT - ELF_FILE_LIMIT);
  assert(!elf32_stage(ELF_FILE_LIMIT + 1) && !elf32_stage(UINT32_MAX));
  assert(elf32_load(original, ELF_FILE_LIMIT + 1, arena, &entry, &end));

  uint32_t base = elf32_stage(ELF_FILE_LIMIT);
  uint8_t *stage = arena + (base - APP_BASE);
  memcpy(image, original, sizeof image);
  word(88, ELF_STAGE_BYTES + 4096);
  memcpy(stage, image, sizeof image);
  memcpy(stage + ELF_STAGE_BYTES + 4096, original + 4096, 4);
  memset(arena, 0xa5, 4104);
  assert(!elf32_load(stage, ELF_FILE_LIMIT, arena, &entry, &end));
  assert(!memcmp(arena + 4096, original + 4096, 4));

  // BSS must not destroy the staging buffer, even for the last PT_LOAD.
  memset(arena, 0xa5, 4104);
  word(104, base - APP_BASE - 4096 + 1);
  memcpy(stage, image, sizeof image);
  assert(elf32_load(stage, ELF_FILE_LIMIT, arena, &entry, &end));
  assert(!entry && arena[0] == 0xa5 && arena[4096] == 0xa5);
  assert(elf32_load(stage + 1, ELF_FILE_LIMIT, arena, &entry, &end));
  assert(!entry && arena[0] == 0xa5);
  word(104, base - APP_BASE - 4096);
  memcpy(stage, image, sizeof image);
  assert(!elf32_load(stage, ELF_FILE_LIMIT, arena, &entry, &end));
  assert(end == base && !memcmp(stage, image, sizeof image));
  puts("XILIANOS LARGE ELF STAGING PASS");
}

static void test_pie(void) {
  // Build a relative layout with an executable header mapping and an RW
  // segment containing DT_FLAGS_1, DT_DEBUG, DT_SYMENT and DT_NULL.
  struct elf32_info info;
  memcpy(image, original, sizeof image);
  word(16, 0x00030003);
  word(24, 192);
  word(32, 0);
  word(44, 3);
  word(48, 0);
  word(60, 0);
  word(68, 256);
  word(72, 256);
  word(92, 4096);
  word(100, 32);
  word(104, 36);
  const uint32_t dyn[] = {2, 4096, 4096, 0, 32, 32, 6, 4};
  const uint32_t tags[] = {0x6ffffffb, 0x08000000, 21, 0, 11, 16, 0, 0};
  memcpy(image + 116, dyn, sizeof dyn);
  memcpy(image + 4096, tags, sizeof tags);
  memset(arena, 0xa5, 4140);
  assert(elf32_load(image, sizeof image, arena, &entry, &end));
  assert(!entry && arena[0] == 0xa5 && arena[4096] == 0xa5);
  assert(!elf32_prepare(image, sizeof image, arena, &info, 1));
  assert(info.entry == APP_BASE + 192 && info.end == APP_BASE + 4132);
  assert(info.phdr == APP_BASE + 52 && info.phnum == 3);
  assert(!memcmp(arena, image, 256) && !memcmp(arena + 4096, tags, sizeof tags));
  assert(!memcmp(arena + 4128, "\0\0\0\0", 4) && arena[4132] == 0xa5);

  // Each failure must leave both mappings and BSS untouched.
  const uint32_t errors[][2] = {
    {24, 0}, {24, 0xfff000c0}, {24, 256}, {60, 4096}, {80, 0x200000},
    {92, 0}, {92, 0xfff01000}, {92, APP_LIMIT - APP_BASE}, {104, 0xffffffff},
    {100, 31}, // Last dynamic byte backed only by BSS.
    {84, 2}, {116, 3}, {116, 7}, {120, 0xfffffff0}, {124, 4100},
    {132, 31}, {136, 33}, {144, 3},
    {4096, 4}, {4100, 0}, {4100, 0x08000001}, // Missing or invalid PIE flag.
    {4104, 1}, {4104, 7}, {4104, 17}, {4104, 23}, {4104, 36}, // Dependencies and relocations.
    {4104, 0}, {4104, 0x70000000}, {4108, 1}, {4116, 8}, {4120, 21}
  };
  memset(arena, 0xa5, 4140);
  for (unsigned i = 0; i < sizeof errors / sizeof errors[0]; ++i) {
    uint32_t off = errors[i][0], saved;
    memcpy(&saved, image + off, sizeof saved);
    word(off, errors[i][1]);
    assert(elf32_prepare(image, sizeof image, arena, &info, 1));
    assert(!info.entry && arena[0] == 0xa5 && arena[4096] == 0xa5 && arena[4128] == 0xa5);
    word(off, saved);
  }
  assert(!elf32_prepare(image, sizeof image, arena, &info, 1));
  puts("XILIANOS ELF32 STATIC PIE HOST PASS");
}

// Reuse test_pie's validated three-header fixture. The relative table is
// file-backed RX at offset 208. Two RW slots reside after PT_DYNAMIC.
static void test_relative(void) {
  struct elf32_info info;
  const uint32_t tags[] = {
    0x6ffffffb, 0x08000000, 17, 208, 18, 16, 19, 8, 0x6ffffffa, 2, 0, 0
  };
  const uint32_t slots[] = {4144, 8, 4148, 8};
  word(100, 56);
  word(104, 60);
  word(108, 6);
  word(132, sizeof tags);
  word(136, sizeof tags);
  memcpy(image + 4096, tags, sizeof tags);
  memcpy(image + 208, slots, sizeof slots);
  word(4144, 192);
  word(4148, 4152);
  memset(arena, 0xa5, 4160);
#ifdef XOS_NO_PIE_REL
  assert(elf32_prepare(image, sizeof image, arena, &info, ELF32_LINUX));
  assert(!info.entry && arena[0] == 0xa5 && arena[4144] == 0xa5);
  puts("XILIANOS ELF32 C2 REL REFUSAL PASS");
#else
  assert(!elf32_prepare(image, sizeof image, arena, &info, ELF32_LINUX));
  // The guest must see the original unbased addends, exactly as on Linux.
  assert(info.entry == APP_BASE + 192 && info.end == APP_BASE + 4156);
  assert(!memcmp(arena + 208, slots, sizeof slots));
  assert(!memcmp(arena + 4096, image + 4096, 56));
  assert(!memcmp(arena + 4152, "\0\0\0\0", 4) && arena[4156] == 0xa5);
  word(216, 4152);
  word(104, 59);  // Only three bytes of the second destination are mapped.
  assert(elf32_prepare(image, sizeof image, arena, &info, ELF32_LINUX));
  word(104, 60);
  assert(!elf32_prepare(image, sizeof image, arena, &info, ELF32_LINUX));
  assert(!memcmp(arena + 4152, "\0\0\0\0", 4));
  word(216, 4148);
  word(4128, 0);  // DT_RELCOUNT is optional.
  word(4132, 0);
  assert(!elf32_prepare(image, sizeof image, arena, &info, ELF32_LINUX));
  memcpy(image + 4096, tags, sizeof tags);
  const uint32_t errors[][2] = {
    {4104, 1}, {4104, 7}, {4104, 36}, {4128, 17}, {4128, 18}, {4128, 19},
    {4108, 0}, {4108, 210}, {4108, 244}, {4108, 4096}, {4108, 0xfffffffc},
    {4116, 0}, {4116, 12}, {4116, 8200}, {4124, 4}, {4132, 1}, {4132, 3},
    {76, 7}, {108, 4}, {108, 7}, {212, 0}, {220, 1}, {220, 0x108},
    {208, 192}, {208, 208}, {208, 4096}, {208, 4140}, {208, 4145},
    {216, 4144}, {216, 4156}, {216, 0xfffffffc}, {104, 55}, {216, 4153},
  };
  memset(arena, 0xa5, 4160);
  for (unsigned i = 0; i < sizeof errors / sizeof errors[0]; ++i) {
    uint32_t off = errors[i][0], saved;
    memcpy(&saved, image + off, sizeof saved);
    word(off, errors[i][1]);
    assert(elf32_prepare(image, sizeof image, arena, &info, ELF32_LINUX));
    assert(!info.entry);
    for (int j = 0; j < 4160; ++j) assert(arena[j] == 0xa5);
    word(off, saved);
  }
  puts("XILIANOS ELF32 SELF RELOCATION PASS");
#endif
}

static void test_tls_template(void) {
  struct elf32_info info;
  memcpy(image, original, sizeof image);
  word(24, APP_BASE + 192);
  word(32, 0);
  word(44, 4);
  word(48, 0);
  word(68, 256);
  word(72, 256);
  const uint32_t tls[] = {7, 4096, APP_BASE + 4096, 0, 4, 12, 4, 4};
  const uint32_t phdr[] = {6, 52, APP_BASE + 52, 0, 128, 128, 4, 4};
  memcpy(image + 116, tls, sizeof tls);
  memcpy(image + 148, phdr, sizeof phdr);
  memset(arena, 0xa5, 4112);
  assert(elf32_load(image, sizeof image, arena, &entry, &end));
  assert(!entry && arena[0] == 0xa5 && arena[4096] == 0xa5);
#ifdef XOS_PC
  const int mode = ELF32_LINUX;
#else
  assert(elf32_prepare(image, sizeof image, arena, &info, ELF32_LINUX));
  assert(!info.entry && arena[0] == 0xa5 && arena[4096] == 0xa5);
  puts("XILIANOS ELF32 TN20 TLS REFUSAL PASS");
  const int mode = ELF32_LINUX_TLS;
#endif
  assert(!elf32_prepare(image, sizeof image, arena, &info, mode));
  assert(info.phdr == APP_BASE + 52 && info.phnum == 4 && info.end == APP_BASE + 4104);
  assert(!memcmp(arena + 4096, original + 4096, 4) && arena[4104] == 0xa5);
  const uint32_t errors[][2] = {
    {148, 7}, {148, 2}, {148, 3}, {156, APP_BASE + 56},
    {120, 0xfffffffc}, {120, 4100}, {124, APP_BASE + 4100}, {124, APP_BASE + 4097},
    {132, 5}, {132, 13}, {136, 0}, {136, 65537}, {144, 0}, {144, 3}, {144, 8192}
  };
  memset(arena, 0xa5, 4112);
  for (unsigned i = 0; i < sizeof errors / sizeof errors[0]; ++i) {
    uint32_t off = errors[i][0], saved;
    memcpy(&saved, image + off, sizeof saved);
    word(off, errors[i][1]);
    assert(elf32_prepare(image, sizeof image, arena, &info, mode));
    assert(!info.entry && arena[0] == 0xa5 && arena[4096] == 0xa5);
    word(off, saved);
  }
  // No .tdata: the runtime allocates and clears .tbss in its own block.
  word(132, 0);
  word(124, APP_BASE - 4);
  assert(elf32_prepare(image, sizeof image, arena, &info, mode));
  word(124, APP_LIMIT - 8);
  assert(elf32_prepare(image, sizeof image, arena, &info, mode));
  word(124, APP_BASE + 2048);
  word(120, sizeof image + 4);
  assert(elf32_prepare(image, sizeof image, arena, &info, mode));
  word(120, 4096);
  assert(!elf32_prepare(image, sizeof image, arena, &info, mode));
  assert(info.entry == APP_BASE + 192 && arena[2048] == 0xa5);
#ifdef XOS_PC
  puts("XILIANOS ELF32 PC STATIC TLS HOST PASS");
#else
  puts("XILIANOS ELF32 COMPACT STATIC TLS HOST PASS");
#endif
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
  test_startup();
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
  test_staging();
  test_pie();
  test_relative();
  test_tls_template();
  puts("XILIANOS ELF32 HOST PASS");
  return 0;
}
