// SPDX-License-Identifier: GPL-3.0-only
// Check a regular file on stdin. No guest code is entered.
#include <inttypes.h>
#include <stdio.h>
#include <string.h>
#ifdef _WIN32
#include <fcntl.h>
#include <io.h>
#endif
#include "../kernel/linux_stack.h"

static uint8_t ram[APP_LIMIT - FILE_BASE];
static uint32_t page[LINUX_PAGE_SIZE / sizeof(uint32_t)];

static int reject(const char *reason) {
  puts(reason);
  return 1;
}

int main(int argc, char **argv) {
  int profile = ELF32_LINUX;
  if (argc == 2 && !strcmp(argv[1], "--gs-tls")) profile = ELF32_LINUX_TLS;
  else if (argc != 1) return reject("Unknown ELF profile");
#ifdef _WIN32
  if (_setmode(_fileno(stdin), _O_BINARY) == -1) return reject("Cannot set binary mode");
#endif
  if (fseek(stdin, 0, SEEK_END)) return reject("Cannot seek input file");
  long length = ftell(stdin);
  if (length < 52 || length > (long)ELF_FILE_LIMIT) return reject("Invalid ELF size");
  if (fseek(stdin, 0, SEEK_SET)) return reject("Cannot rewind input file");

  uint32_t size = (uint32_t)length;
  uint32_t stage = elf32_stage(size);
  if (stage < FILE_BASE || stage > APP_LIMIT - size) return reject("Invalid ELF staging range");
  // The loader derives the ceiling from the actual distance to the arena.
  uint8_t *arena = ram + (APP_BASE - FILE_BASE);
  uint8_t *image = ram + (stage - FILE_BASE);
  if (fread(image, 1, size, stdin) != size || fgetc(stdin) != EOF || ferror(stdin))
    return reject("Cannot read complete input file");
  printf("size=%" PRIu32 " stage=0x%08" PRIx32 " ceiling=0x%08" PRIx32 " ",
         size, stage, stage < APP_BASE ? APP_LIMIT : stage);
  // The UART sender also restricts EI_OSABI to System V or Linux.
  if (image[7] != 0 && image[7] != 3) return reject("Unsupported ELF OSABI (expected 0 or 3)");
  struct elf32_info info;
  const char *error = elf32_prepare(image, size, arena, &info, profile);
  if (error) return reject(error);
  const char *args[] = {":uart"};
  uint32_t esp = linux_stack(page, &info, 1, args, NULL);
  if (!esp) return reject("Invalid Linux initial stack");
  printf("entry=0x%08" PRIx32 " end=0x%08" PRIx32 " phdr=0x%08" PRIx32
         " phnum=%" PRIu32 " esp=0x%08" PRIx32 "\n",
         info.entry, info.end, info.phdr, info.phnum, esp);
  return 0;
}
