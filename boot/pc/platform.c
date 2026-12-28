// SPDX-License-Identifier: GPL-3.0-only
// Minimal Multiboot v1 PC target: conventional memory and high RAM, COM1 only.
#include "tn20.h"
#include "vfs.h"
#include "path.h"
#include "elf32.h"
#include <string.h>

struct multiboot_info {
  uint32_t flags, lower_kib, upper_kib;
};

extern int main(void);
extern uint8_t __bss_end[];

void pc_start(uint32_t magic, const struct multiboot_info *mb) {
  // 16550 COM1 at 115200 8N1. Polling only, no PIC or IRQ unmasking.
  tn20_out(0x3f9, 0);
  tn20_out(0x3fb, 0x80);
  tn20_out(0x3f8, 1);
  tn20_out(0x3f9, 0);
  tn20_out(0x3fb, 3);
  tn20_out(0x3fa, 7);
  tn20_out(0x3fc, 3);

  if (magic != 0x2badb002 || !mb || !(mb->flags & 1)) {
    tn20_puts("Missing Multiboot v1 memory information\r\n");
    return;
  }
  // The common ELF loader stages small files at 256-384 KiB. Other
  // runtime storage is above 1 MiB, including the entire PC RAMFS.
  if (mb->lower_kib < (FILE_BASE + ELF_STAGE_BYTES) / 1024 ||
      mb->upper_kib < ((uintptr_t)__bss_end - 0x100000 + 1023) / 1024) {
    tn20_puts("Insufficient contiguous memory\r\n");
    return;
  }
  tn20_puts("XilianOS Multiboot v1 OK\r\n");
  memcpy(shell_cwd, "/ram", 5);
  main();
  while (!(tn20_in(0x3fd) & 0x40)) {}
}

// Never probe SD, ATA or BIOS drives. Explicitly fail absent volume requests.
static int absent_stat(const char *path, struct xos_stat *st) {
  (void)path;
  (void)st;
  return -19;
}

static int absent_open(struct file *file, const char *path) {
  (void)file;
  (void)path;
  return -19;
}

const struct fs_ops fat_ops = {.stat = absent_stat, .open = absent_open};

int fs_publish(const char *name, const uint8_t *data, unsigned size) {
  (void)name;
  (void)data;
  (void)size;
  return -19;
}

void fat_probe(void) { tn20_puts("SD unavailable on PC\r\n"); }
void fs_sdboot(void) { fat_probe(); }
