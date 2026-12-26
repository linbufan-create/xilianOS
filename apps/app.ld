/* SPDX-License-Identifier: GPL-3.0-only */
OUTPUT_FORMAT(elf32-i386)
ENTRY(xos_main)
PHDRS {
  code PT_LOAD FILEHDR PHDRS FLAGS(5);
  data PT_LOAD FLAGS(6);
}
SECTIONS {
  . = 0x100000 + SIZEOF_HEADERS;
  .text : { *(.text .text.*) } :code
  .rodata : { *(.rodata .rodata.*) } :code
  . = ALIGN(4096);
  .data : { *(.data .data.*) } :data
  .bss (NOLOAD) : { *(.bss .bss.*) *(COMMON) } :data
  /DISCARD/ : { *(.comment .note* .eh_frame* .llvm_addrsig) }
}
ASSERT(. <= 0x780000, "Application would overlap the application stack")
