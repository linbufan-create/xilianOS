; SPDX-License-Identifier: GPL-3.0-only
; GRUB Multiboot v1 entry. No BIOS calls or inherited stack/segment selectors.
bits 32
section .multiboot progbits alloc noexec nowrite align=4
magic equ 0x1badb002
flags equ 3                      ; align modules and supply memory sizes
    dd magic, flags, -(magic + flags)

section .text
global _start
extern pc_start
_start:
    cli
    cld
    lgdt [gdt_ptr]
    jmp 0x08:.flat
.flat:
    mov dx,0x10
    mov ds,dx
    mov es,dx
    mov fs,dx
    mov gs,dx
    mov ss,dx
    mov esp,stack_top
    xor ebp,ebp
    sub esp,8
    push ebx                     ; Multiboot information structure
    push eax                     ; loader magic
    call pc_start
.stop:
    cli
    hlt
    jmp .stop

section .data align=8
gdt:
    dq 0
    dq 0x00cf9a000000ffff         ; code 0x08, used by the kernel IDT gates
    dq 0x00cf92000000ffff         ; data 0x10
    times 3 dq 0                  ; reserve entries 3..5
global pc_tls_slots
pc_tls_slots:
    times 3 dq 0                  ; i386 TLS entries 6..8, see tls.c
gdt_ptr:
    dw gdt_ptr - gdt - 1
    dd gdt

section .bss align=16
    resb 65536
stack_top:
