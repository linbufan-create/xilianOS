// SPDX-License-Identifier: GPL-3.0-only
// XL33 flat, same-level gates. Only trusted code executes in this address space.
#include "tn20.h"
#include "idt.h"

struct gate { uint32_t low, high; };
struct __attribute__((packed)) idtr { uint16_t limit; uint32_t base; };
static volatile struct gate table[256] __attribute__((aligned(8)));
_Static_assert(sizeof(struct idtr) == 6 && sizeof(table) == 2048, "IA-32 IDT layout");

int idt_available(void) {
#ifdef XOS_PC
  return 1; // Flat protected mode with a local GDT, native LIDT.
#else
  return tn20_in(0x99) == 0x80 && tn20_in(0x9a) == 1;
#endif
}

static void load_table(void) {
  const struct idtr desc = {sizeof table - 1, (uintptr_t)table};
  __asm__ volatile ("lidtl %0" : : "m"(desc) : "memory");
}

static void install(volatile struct gate *slot, void (*entry)(void), unsigned attr) {
  uintptr_t addr = (uintptr_t)entry;
  slot->high = 0;
  slot->low = 0x80000u | (addr & 0xffffu);
  slot->high = (addr & 0xffff0000u) | attr;
}

// Distinct handlers make wrong vector selection observable from the test ELF.
// The breakpoint handler also exercises nested entry and both IRETD frames.
extern void probe3(void), probe4(void), probe81(void), probeff(void);
__asm__(
  ".text\n"
  "probe3: int $0x81\n"
  "  addl $3, %eax\n"
  "  iretl\n"
  "probe4: movl $4, %eax\n"
  "  iretl\n"
  "probe81: movl $0x81, %eax\n"
  "  iretl\n"
  "probeff: movl $0xff, %eax\n"
  "  iretl\n"
);

void idt_begin(void (*syscall)(void), int probe) {
  if (idt_available()) {
    install(&table[0x80], syscall, 0x8e00);
    if (probe) {
      install(&table[3], probe3, 0x8f00);
      install(&table[4], probe4, 0x8f00);
      install(&table[0x81], probe81, 0x8e00);
      install(&table[0xff], probeff, 0x8e00);
    }
    load_table();
  } else if (tn20_in(0x99) == 0x80) {
    install((volatile struct gate *)0x400, syscall, 0x8e00);
  }
}

void idt_end(void) {
  if (idt_available()) {
    // A trusted ELF may have issued its own LIDT. Reclaim the table on exit.
    for (unsigned i = 0; i < 256; ++i) table[i].high = 0;
    load_table();
  } else if (tn20_in(0x99) == 0x80) {
    ((volatile struct gate *)0x400)->high = 0;
  }
}
