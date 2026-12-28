# SPDX-License-Identifier: GPL-3.0-only
# Linux i386 entry: argc and argv are on the initial stack. No XOS API pointer.
.text
.global _start
.type _start,@function
_start:
    mov (%esp), %eax
    lea 4(%esp), %ecx
    and $-16, %esp
    sub $8, %esp
    push %ecx
    push %eax
    call main
    mov %eax, %ebx
    mov $1, %eax
    int $0x80
.size _start, .-_start
.section .note.GNU-stack,"",@progbits
