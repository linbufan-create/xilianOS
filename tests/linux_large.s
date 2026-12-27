# SPDX-License-Identifier: GPL-3.0-only
# Linux ET_EXEC test. The message must be loaded from beyond file offset 128 KiB.
.global _start
.text
_start:
    mov $1, %ebx
    mov $message, %ecx
    mov $length, %edx
    mov $4, %eax
    int $0x80
    mov $1, %ebx
    cmp $length, %eax
    jne done
    xor %ebx, %ebx
done:
    mov $1, %eax
    int $0x80
.section .rodata
    .fill 131073, 1, 0xa5
message:
    .ascii "i386 high segment OK\n"
.set length, . - message
