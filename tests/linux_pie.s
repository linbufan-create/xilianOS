# SPDX-License-Identifier: GPL-3.0-only
# Static i386 PIE. Derive all addresses from the current instruction pointer.
# Run twice to check the loader restores both data and zero-filled storage.
.global _start
.text
_start:
    call 1f
1:  pop %ebp
    mov $11, %ebx
    cmpl $0x786f7332, data_word - 1b(%ebp)
    jne fail
    cmpl $0, zero_word - 1b(%ebp)
    jne fail
    movl $0, data_word - 1b(%ebp)
    movl $1, zero_word - 1b(%ebp)
    mov (%esp), %eax
    lea 8(%esp,%eax,4), %esi
env:
    mov (%esi), %eax
    add $4, %esi
    test %eax, %eax
    jnz env
    mov $12, %ebx
    xor %edi, %edi
aux:
    mov (%esi), %eax
    mov 4(%esi), %ecx
    add $8, %esi
    test %eax, %eax
    jz done
    cmp $3, %eax
    jne phnum
    # LLD maps the ELF header at VA 0 with the program table at offset 52.
    lea -52(%ecx), %edx
    cmpl $0x464c457f, (%edx)
    jne fail
    cmpw $3, 16(%edx)
    jne fail
    cmpl $52, 28(%edx)
    jne fail
    cmpw $32, 42(%edx)
    jne fail
    mov 24(%edx), %eax
    add %edx, %eax
    lea _start - 1b(%ebp), %ecx
    cmp %ecx, %eax
    jne fail
    or $1, %edi
    jmp aux
phnum:
    cmp $5, %eax
    jne base
    mov %ecx, %ebx
    or $2, %edi
    jmp aux
base:
    cmp $7, %eax
    jne entry
    test %ecx, %ecx
    jnz fail
    or $4, %edi
    jmp aux
entry:
    cmp $9, %eax
    jne aux
    lea _start - 1b(%ebp), %eax
    cmp %eax, %ecx
    jne fail
    or $8, %edi
    jmp aux
done:
    mov %ebx, %ecx
    mov $13, %ebx
    cmp $15, %edi
    jne fail
    movzwl 44(%edx), %eax
    cmp %eax, %ecx
    jne fail
    mov $4, %eax
    mov $1, %ebx
    lea message - 1b(%ebp), %ecx
    mov $length, %edx
    int $0x80
    cmp $length, %eax
    jne fail
    xor %ebx, %ebx
fail:
    mov $1, %eax
    int $0x80
    ud2
message: .ascii "i386 PIE OK\n"
.set length, . - message
.data
.balign 4
data_word: .long 0x786f7332
.bss
.balign 4
zero_word: .long 0
