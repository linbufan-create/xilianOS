# SPDX-License-Identifier: GPL-3.0-only
# Standalone Linux i386 ELF. No C runtime, entry stack or XilianOS API.
.global _start
.text
_start:
    mov $4, %eax
    mov $1, %ebx
    mov $msg, %ecx
    mov $len, %edx
    int $0x80
    cmp $len, %eax
    jne failed
    mov $37, %ebx
    jmp done
failed:
    mov $1, %ebx
done:
    mov $1, %eax
    int $0x80
msg: .ascii "i386 write OK\n"
.set len, . - msg
