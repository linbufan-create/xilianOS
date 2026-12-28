/* SPDX-License-Identifier: GPL-3.0-only */
/* Leave 1-8 MiB for the existing ELF arena, heap and application stack. */
OUTPUT_FORMAT(elf32-i386)
ENTRY(_start)
PHDRS {
  code PT_LOAD FLAGS(5);
  data PT_LOAD FLAGS(6);
}
SECTIONS {
  . = 0x800000;
  .multiboot : { KEEP(*(.multiboot)) } :code
  .text : { *(.text .text.*) } :code
  .rodata : { *(.rodata .rodata.*) } :code
  . = ALIGN(4096);
  .data : { *(.data .data.*) } :data
  .bss (NOLOAD) : ALIGN(16) {
    *(.bss .bss.*) *(COMMON)
    . = ALIGN(16);
    __bss_end = .;
  } :data
  /DISCARD/ : { *(.comment .note* .eh_frame* .llvm_addrsig) }
}
ASSERT(SIZEOF(.multiboot) == 12, "Invalid Multiboot v1 header")
ASSERT(__bss_end <= 0xc00000, "PC kernel exceeds reserved high RAM")
