// SPDX-License-Identifier: GPL-3.0-only
// Trusted programs share the machine with the kernel. No MMU or trap handler.
#include "tn20.h"
#include "app.h"
#include "elf32.h"
#include "fs.h"
#include "../apps/xos.h"

static const uint8_t demo[] = {
#include "../build/demo.inc"
};

extern uint8_t __bss_end[];
#define FILE_BASE 0x40000u
_Static_assert(FILE_BASE + ELF_FILE_LIMIT <= APP_BASE, "ELF staging area");
extern int app_enter(uint32_t entry, int argc, const char **argv, const struct xos_api *api);

// Save the kernel stack, call the app with a 16-byte aligned call site and
// restore the callee-saved registers even when the app uses the full register set.
__asm__(
  ".text\n"
  "app_enter:\n"
  "  pushl %ebp\n"
  "  pushl %ebx\n"
  "  pushl %esi\n"
  "  pushl %edi\n"
  "  movl %esp, %edx\n"
  "  movl $0x7f0000, %esp\n"
  "  pushl %edx\n"
  "  pushl 32(%edx)\n"
  "  pushl 28(%edx)\n"
  "  pushl 24(%edx)\n"
  "  call *20(%edx)\n"
  "  movl 12(%esp), %esp\n"
  "  popl %edi\n"
  "  popl %esi\n"
  "  popl %ebx\n"
  "  popl %ebp\n"
  "  ret\n"
);

static int at_line_start;
static void app_puts(const char *text) {
  while (*text) {
    char c = *text++;
    if (c == '\r') continue;
    if (c == '\n') tn20_putc('\r');
    tn20_putc(c == 30 ? '?' : c);
    at_line_start = c == '\n';
  }
}

static const struct xos_api api = {XOS_ABI_VERSION, app_puts};

static void show_status(int status) {
  if (!at_line_start) tn20_puts("\r\n");
  tn20_puts("Exit ");
  unsigned n = (unsigned)status;
  if (status < 0) {
    tn20_putc('-');
    n = 0u - n;
  }
  char digits[10];
  unsigned i = 0;
  do {
    digits[i++] = '0' + n % 10;
    n /= 10;
  } while (n);
  while (i) tn20_putc(digits[--i]);
  tn20_puts("\r\n");
}

// Split in place. Double quotes allow spaces in a FAT long name or argument.
static int split(char *p, const char **argv) {
  int argc = 0;
  for (;;) {
    while (*p == ' ') ++p;
    if (!*p) break;
    if (argc == 8) return -1;
    char sep = ' ';
    if (*p == '"') {
      ++p;
      sep = '"';
    }
    argv[argc++] = p;
    while (*p && *p != sep) ++p;
    if (sep == '"' && (!*p || (p[1] && p[1] != ' '))) return -1;
    if (*p) *p++ = 0;
  }
  argv[argc] = 0;
  return argc;
}

void run_app(char *args) {
  const char *argv[9];
  int argc = split(args, argv);
  if (argc <= 0 || !*argv[0]) {
    tn20_puts("Usage: run PATH [ARG ...] (max 8 words)\r\n");
    return;
  }
  if ((uintptr_t)__bss_end > FILE_BASE) {
    tn20_puts("Kernel too large for ELF staging\r\n");
    return;
  }
  const uint8_t *image = demo;
  uint32_t size = sizeof demo;
  const char *a = argv[0], *b = ":demo";
  while (*a && *a == *b) { ++a; ++b; }
  if (*a || *b) {
    uint8_t *buffer = (uint8_t *)FILE_BASE;
    if (!fs_read_image(argv[0], buffer, ELF_FILE_LIMIT, &size)) return;
    image = buffer;
  }
  uint32_t entry;
  const char *error = elf32_load(image, size, (uint8_t *)APP_BASE, &entry);
  if (error) {
    tn20_puts(error);
    tn20_puts("\r\n");
    return;
  }
  at_line_start = 1;
  show_status(app_enter(entry, argc, argv, &api));
}
