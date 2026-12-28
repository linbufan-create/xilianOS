// SPDX-License-Identifier: GPL-3.0-only
// Trusted programs share the machine with the kernel. No MMU or privilege isolation.
#include "console.h"
#include "tn20.h"
#include "app.h"
#include "idt.h"
#include "syscall.h"
#include "elf32.h"
#include "linux_stack.h"
#include "linux_tls.h"
#include "fs.h"
#include "../apps/xos.h"

static const uint8_t fb_demo[] = {
#include "../build/fbdemo.inc"
};

static const uint8_t fb_probe[] = {
#include "../build/linux_fb.inc"
};

static const uint8_t memory_demo[] = {
#include "../build/linux_memory.inc"
};

static const uint8_t cwd_demo[] = {
#include "../build/linux_cwd.inc"
};

static const uint8_t files_demo[] = {
#include "../build/linux_files.inc"
};

static const uint8_t abi_demo[] = {
#include "../build/abi.inc"
};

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
_Static_assert(FILE_BASE + ELF_STAGE_BYTES <= APP_BASE, "ELF staging area");
extern int app_enter(uint32_t entry, int argc, const char **argv, const struct xos_api *api,
                     uint32_t linux_sp);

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
#ifdef XOS_PC
  // Enter C with forward string operations. IRET restores the caller's DF.
  "  cld\n"
#endif
  "  cmpl $0, linux_mode\n"
  "  je 2f\n"
  "  cmpl $252, %eax\n"
  "  je 3f\n"
  "  cmpl $1, %eax\n"
  "  jne 1f\n"
  "3:\n"
  "  movzbl %bl, %eax\n"
#ifndef XOS_NO_FORK
  "  cmpl $0, linux_child\n"
  "  je app_done\n"
  // Leave the child's stack before restoring even the first parent page.
  "  movl kernel_sp, %esp\n"
  "  subl $8, %esp\n"
  "  pushl %eax\n"
  "  call linux_child_exit\n"
#else
  "  jmp app_done\n"
#endif
  "2:\n"
  "  cmpl $1, %eax\n"
  "  jne 1f\n"
  "  movl %ebx, %eax\n"
  "  jmp app_done\n"
  "1:\n"
  "  pushl %ebp\n"
  "  movl %esp, %ebp\n"
#ifndef XOS_NO_FORK
  "  movl %ebp, linux_frame\n"
#endif
  "  movl kernel_sp, %esp\n"
  // Seven cdecl words align the kernel call site. The saved EBP is arg 6.
  "  pushl (%ebp)\n"
  "  pushl %edi\n"
  "  pushl %esi\n"
  "  pushl %edx\n"
  "  pushl %ecx\n"
  "  pushl %ebx\n"
  "  pushl %eax\n"
  "  call syscall_dispatch\n"
  "  movl %ebp, %esp\n"
  "  popl %ebp\n"
  "  ret\n"
#ifndef XOS_NO_FORK
  // Resume through the parent's original interrupt frame. The caller's
  // ECX, EDX, EIP and EFLAGS are already in the restored application stack.
  "  .global app_resume\n"
  "app_resume:\n"
  "  movl 20(%esp), %eax\n"
  "  movl 16(%esp), %edi\n"
  "  movl 12(%esp), %esi\n"
  "  movl 8(%esp), %ebx\n"
  "  movl 4(%esp), %esp\n"
  "  popl %ebp\n"
  "  ret\n"
#endif
  "app_enter:\n"
  "  pushl %ebp\n"
  "  pushl %ebx\n"
  "  pushl %esi\n"
  "  pushl %edi\n"
  "  movl %esp, %edx\n"
  "  movl %esp, kernel_sp\n"
  "  cmpl $0, 36(%edx)\n"
  "  je 4f\n"
  // Linux _start sees argc at ESP, without a return PC or XilianOS API.
  "  movl 20(%edx), %eax\n"
  "  movl 36(%edx), %esp\n"
  "linux_start:\n"
#ifdef XOS_PC
  "  cld\n"
#endif
  "  xorl %ebp, %ebp\n"
  "  xorl %ebx, %ebx\n"
  "  xorl %ecx, %ecx\n"
  "  xorl %esi, %esi\n"
  "  xorl %edi, %edi\n"
  "  xorl %edx, %edx\n"
  "  jmp *%eax\n"
  // execve discards the old interrupt frame. Do not save another kernel_sp.
  "  .global app_replace\n"
  "app_replace:\n"
  "  movl 4(%esp), %eax\n"
  "  movl 8(%esp), %esp\n"
  "  jmp linux_start\n"
  "4:\n"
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
    if (c == '\r') { screen_putc(c); continue; }
    if (c == '\n') con_putc('\r');
    con_putc(c == 30 ? '?' : c);
    at_line_start = c == '\n';
  }
}

static void app_puts(const char *text) {
  while (*text) console_write(text++, 1);
}

static const struct xos_api api = {XOS_ABI_VERSION, app_puts, syscall_gate};

static void show_status(int status) {
  if (!at_line_start) con_puts("\r\n");
  con_puts("Exit ");
  unsigned n = (unsigned)status;
  if (status < 0) {
    con_putc('-');
    n = 0u - n;
  }
  char digits[10];
  unsigned i = 0;
  do {
    digits[i++] = '0' + n % 10;
    n /= 10;
  } while (n);
  while (i) con_putc(digits[--i]);
  con_puts("\r\n");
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

static int int80_available(void) {
#ifdef XOS_PC
  return idt_available();
#else
  return tn20_in(0x99) == 0x80;
#endif
}

static int named(const char *a, const char *b) {
  while (*a && *a == *b) { ++a; ++b; }
  return *a == *b;
}

int run_app(char *args, int linux_abi, const char *executable) {
  // Native arguments live in the app stack. Keep Linux inputs off the page
  // that linux_stack clears before writing strings and pointer vectors.
  const char *words[9];
  char text[64];
  const char **argv = linux_abi ? words : (const char **)0x7eff00;
  char *copy = linux_abi ? text : (char *)0x7eff40;
  unsigned i = 0;
  do {
    if (i == 64) return 0;
    copy[i] = args[i];
  } while (args[i++]);
  int argc = split(copy, argv);
  if (argc <= 0 || !*argv[0]) {
    con_puts(linux_abi ? "Usage: linux PATH [ARG ...] (max 8 words)\r\n" :
              "Usage: run PATH [ARG ...] (max 8 words)\r\n");
    return 0;
  }
#ifndef XOS_PC
  if ((uintptr_t)__bss_end > FILE_BASE) {
    con_puts("Kernel too large for ELF staging\r\n");
    return 0;
  }
#endif
  int probe = !linux_abi && named(argv[0], ":idt");
  const uint8_t *image = demo;
  uint32_t size = sizeof demo;
  if (linux_abi && !int80_available()) {
    con_puts("INT 80h unavailable on this bitstream\r\n");
    return 0;
  }
  if (named(argv[0], ":fb")) {
    image = linux_abi ? fb_probe : fb_demo;
    size = linux_abi ? sizeof fb_probe : sizeof fb_demo;
  } else if (linux_abi && named(argv[0], ":uart")) {
    if (!receive_elf(&image, &size)) return 0;
  } else if (linux_abi && named(argv[0], ":memory")) {
    image = memory_demo;
    size = sizeof memory_demo;
  } else if (linux_abi && named(argv[0], ":cwd")) {
    image = cwd_demo;
    size = sizeof cwd_demo;
  } else if (linux_abi && named(argv[0], ":files")) {
    image = files_demo;
    size = sizeof files_demo;
  } else if (linux_abi && named(argv[0], ":abi")) {
    image = abi_demo;
    size = sizeof abi_demo;
  } else if (probe) {
    if (!idt_available()) {
      con_puts("Programmable IDT unavailable on this bitstream\r\n");
      return 0;
    }
    image = idtcheck;
    size = sizeof idtcheck;
  } else if (!linux_abi && named(argv[0], ":int80")) {
    if (!int80_available()) {
      con_puts("INT 80h unavailable on this bitstream\r\n");
      return 0;
    }
    image = intcheck;
    size = sizeof intcheck;
  } else if (!linux_abi && named(argv[0], ":libc")) {
    image = libdemo;
    size = sizeof libdemo;
  } else if (!linux_abi && named(argv[0], ":sys")) {
    image = syscheck;
    size = sizeof syscheck;
  } else if (linux_abi || !named(argv[0], ":demo")) {
    // Installed commands keep their short argv[0] but load from a fixed RAM path.
    if (!fs_read_image(executable ? executable : argv[0], &image, &size)) return 0;
  }
  struct elf32_info info;
  int mode = linux_abi ? ELF32_LINUX : ELF32_NATIVE;
#ifndef XOS_PC
  if (linux_abi && compact_tls_available()) mode = ELF32_LINUX_TLS;
#endif
  const char *error = elf32_prepare(image, size, (uint8_t *)APP_BASE, &info, mode);
  if (error) {
    con_puts(error);
    con_puts("\r\n");
    return 0;
  }
  uint32_t sp = 0;
  if (linux_abi) {
    sp = linux_stack((uint32_t *)LINUX_STACK_PAGE, &info, argc, argv, executable);
    if (!sp) {
      con_puts("Invalid Linux initial stack\r\n");
      return 0;
    }
  }
  at_line_start = 1;
  console_suspend();
  syscall_begin(info.end, linux_abi);
  idt_begin(int80_entry, probe);
  int status = app_enter(info.entry, argc, argv, &api, sp);
  linux_tls_reset();
  idt_end();
  fs_cleanup();
  console_resume();
  show_status(status);
  return 1;
}
