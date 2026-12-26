// SPDX-License-Identifier: GPL-3.0-only
// Trusted programs share the machine with the kernel. No MMU or privilege isolation.
#include "tn20.h"
#include "app.h"
#include "idt.h"
#include "syscall.h"
#include "elf32.h"
#include "fs.h"
#include "../apps/xos.h"

static const uint8_t demo[] = {
#include "../build/demo.inc"
};

static const uint8_t libdemo[] = {
#include "../build/libdemo.inc"
};

static const uint8_t idtcheck[] = {
#include "../build/idtcheck.inc"
};

static const uint8_t intcheck[] = {
#include "../build/intcheck.inc"
};

static const uint8_t syscheck[] = {
#include "../build/syscheck.inc"
};

extern uint8_t __bss_end[];
extern void int80_entry(void);
_Static_assert(FILE_BASE + ELF_FILE_LIMIT <= APP_BASE, "ELF staging area");
extern int app_enter(uint32_t entry, int argc, const char **argv, const struct xos_api *api);

// Save the kernel stack, call the app with a 16-byte aligned call site and
// restore the callee-saved registers even when the app uses the full register set.
__asm__(
  ".text\n"
  ".bss\n"
  ".balign 4\n"
  "kernel_sp: .long 0\n"
  ".text\n"
  ".global int80_entry\n"
  "int80_entry:\n"
  "  pushl %ecx\n"
  "  pushl %edx\n"
  "  call syscall_gate\n"
  "  popl %edx\n"
  "  popl %ecx\n"
  "  iretl\n"
  ".global syscall_gate\n"
  "syscall_gate:\n"
  "  cmpl $1, %eax\n"
  "  jne 1f\n"
  "  movl %ebx, %eax\n"
  "  jmp app_done\n"
  "1:\n"
  "  pushl %ebp\n"
  "  movl %esp, %ebp\n"
  "  movl kernel_sp, %esp\n"
  "  subl $12, %esp\n"
  "  pushl %edx\n"
  "  pushl %ecx\n"
  "  pushl %ebx\n"
  "  pushl %eax\n"
  "  call syscall_dispatch\n"
  "  movl %ebp, %esp\n"
  "  popl %ebp\n"
  "  ret\n"
  "app_enter:\n"
  "  pushl %ebp\n"
  "  pushl %ebx\n"
  "  pushl %esi\n"
  "  pushl %edi\n"
  "  movl %esp, %edx\n"
  "  movl %esp, kernel_sp\n"
  "  movl $0x7eff00, %esp\n"
  "  pushl %edx\n"
  "  pushl 32(%edx)\n"
  "  pushl 28(%edx)\n"
  "  pushl 24(%edx)\n"
  "  call *20(%edx)\n"
  "app_done:\n"
  "  movl kernel_sp, %esp\n"
  "  popl %edi\n"
  "  popl %esi\n"
  "  popl %ebx\n"
  "  popl %ebp\n"
  "  ret\n"
);

static int at_line_start;
void console_write(const char *text, unsigned count) {
  while (count--) {
    char c = *text++;
    if (c == '\r') continue;
    if (c == '\n') tn20_putc('\r');
    tn20_putc(c == 30 ? '?' : c);
    at_line_start = c == '\n';
  }
}

static void app_puts(const char *text) {
  while (*text) console_write(text++, 1);
}

static const struct xos_api api = {XOS_ABI_VERSION, app_puts, syscall_gate};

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

static int named(const char *a, const char *b) {
  while (*a && *a == *b) { ++a; ++b; }
  return *a == *b;
}

void run_app(char *args) {
  // Place argv and strings in the reserved top 256 bytes of the app stack.
  const char **argv = (const char **)0x7eff00;
  char *copy = (char *)0x7eff40;
  unsigned i = 0;
  do {
    if (i == 64) return;
    copy[i] = args[i];
  } while (args[i++]);
  int argc = split(copy, argv);
  if (argc <= 0 || !*argv[0]) {
    tn20_puts("Usage: run PATH [ARG ...] (max 8 words)\r\n");
    return;
  }
  if ((uintptr_t)__bss_end > FILE_BASE) {
    tn20_puts("Kernel too large for ELF staging\r\n");
    return;
  }
  int probe = named(argv[0], ":idt");
  const uint8_t *image = demo;
  uint32_t size = sizeof demo;
  if (probe) {
    if (!idt_available()) {
      tn20_puts("Programmable IDT unavailable on this bitstream\r\n");
      return;
    }
    image = idtcheck;
    size = sizeof idtcheck;
  } else if (named(argv[0], ":int80")) {
    if (tn20_in(0x99) != 0x80) {
      tn20_puts("INT 80h unavailable on this bitstream\r\n");
      return;
    }
    image = intcheck;
    size = sizeof intcheck;
  } else if (named(argv[0], ":libc")) {
    image = libdemo;
    size = sizeof libdemo;
  } else if (named(argv[0], ":sys")) {
    image = syscheck;
    size = sizeof syscheck;
  } else if (!named(argv[0], ":demo")) {
    uint8_t *buffer = (uint8_t *)FILE_BASE;
    if (!fs_read_image(argv[0], buffer, ELF_FILE_LIMIT, &size)) return;
    image = buffer;
  }
  uint32_t entry, end;
  const char *error = elf32_load(image, size, (uint8_t *)APP_BASE, &entry, &end);
  if (error) {
    tn20_puts(error);
    tn20_puts("\r\n");
    return;
  }
  at_line_start = 1;
  syscall_begin(end);
  idt_begin(int80_entry, probe);
  int status = app_enter(entry, argc, argv, &api);
  idt_end();
  fs_cleanup();
  show_status(status);
}
