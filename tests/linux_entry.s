# SPDX-License-Identifier: GPL-3.0-only
# Freestanding Linux i386 ELF. Run with no arguments or: alpha "two words".
.global _start
.text
_start:
    mov $11, %ebx
    test $15, %esp
    jnz fail
    test %edx, %edx
    jnz fail
    mov (%esp), %ecx
    mov 4(%esp), %eax
    cmpb $0, (%eax)
    je fail
    cmp $1, %ecx
    je args_ok
    cmp $3, %ecx
    jne fail
    mov 8(%esp), %eax
    cmpl $0x68706c61, (%eax)
    jne fail
    cmpw $0x61, 4(%eax)
    jne fail
    mov 12(%esp), %eax
    cmpl $0x206f7774, (%eax)
    jne fail
    cmpl $0x64726f77, 4(%eax)
    jne fail
    cmpw $0x73, 8(%eax)
    jne fail
args_ok:
    lea 4(%esp,%ecx,4), %esi
    cmpl $0, (%esi)
    jne fail
    mov $12, %ebx
    xor %edi, %edi
env:
    add $4, %esi
    mov (%esi), %eax
    test %eax, %eax
    jz env_end
    cmpl $0x474e414c, (%eax)
    jne env
    cmpw $0x433d, 4(%eax)
    jne env
    cmpb $0, 6(%eax)
    jne env
    inc %edi
    jmp env
env_end:
    cmp $1, %edi
    jne fail
    mov $13, %ebx
    add $4, %esi
    xor %edi, %edi
aux:
    mov (%esi), %eax
    mov 4(%esi), %ecx
    add $8, %esi
    test %eax, %eax
    jz aux_end
    cmp $3, %eax
    jne phent
    # ABI.ELF has an ELF32 header immediately before its PHDR table.
    cmpl $0x464c457f, -52(%ecx)
    jne fail
    movzwl -8(%ecx), %ebp
    or $1, %edi
phent:
    cmp $4, %eax
    jne phnum
    cmp $32, %ecx
    jne fail
    or $2, %edi
phnum:
    cmp $5, %eax
    jne pagesz
    mov %ecx, %edx
    or $4, %edi
pagesz:
    cmp $6, %eax
    jne base
    cmp $4096, %ecx
    jne fail
    or $8, %edi
base:
    cmp $7, %eax
    jne entry
    test %ecx, %ecx
    jnz fail
    or $16, %edi
entry:
    cmp $9, %eax
    jne execfn
    cmp $_start, %ecx
    jne fail
    or $32, %edi
execfn:
    cmp $31, %eax
    jne aux
    cmpb $0, (%ecx)
    je fail
    or $64, %edi
    jmp aux
aux_end:
    test %ecx, %ecx
    jnz fail
    cmp $127, %edi
    jne fail
    cmp %ebp, %edx
    jne fail
    mov %esp, saved_sp
    mov $0x7fffffff, %eax
    mov $11, %ebx
    mov $22, %ecx
    mov $33, %edx
    mov $44, %esi
    mov $55, %edi
    mov $66, %ebp
    int $0x80
    cmp $-38, %eax
    jne regs
    cmp $11, %ebx
    jne regs
    cmp $22, %ecx
    jne regs
    cmp $33, %edx
    jne regs
    cmp $44, %esi
    jne regs
    cmp $55, %edi
    jne regs
    cmp $66, %ebp
    jne regs
    cmp saved_sp, %esp
    jne regs
    mov $6, %eax
    mov $-1, %ebx
    int $0x80
    cmp $-9, %eax
    jne errors
    mov $4, %eax
    mov $1, %ebx
    xor %ecx, %ecx
    mov $1, %edx
    int $0x80
    cmp $-14, %eax
    jne errors
    mov $4, %eax
    mov $1, %ebx
    mov $message, %ecx
    mov $length, %edx
    int $0x80
    cmp $length, %eax
    jne errors
    mov $293, %ebx
    mov $252, %eax
    int $0x80
    ud2
regs:
    mov $14, %ebx
    jmp fail
errors:
    mov $15, %ebx
fail:
    mov $1, %eax
    int $0x80
    ud2
message: .ascii "i386 stack envp auxv regs errno OK\n"
.set length, . - message
.bss
.balign 4
saved_sp: .long 0
