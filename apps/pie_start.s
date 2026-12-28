# SPDX-License-Identifier: GPL-3.0-only
# Freestanding i386 static PIE entry for zero-origin LLD executables.
# XilianOS validates the mappings and write ranges before transferring
# control. As on Linux, the guest must apply its own R_386_RELATIVE entries.
.global _xos_pie_start
.type _xos_pie_start, @function
.text
_xos_pie_start:
    push %eax
    push %ebx
    push %ecx
    push %edx
    push %esi
    push %edi
    push %ebp

    # Skip argc, argv and envp. The first PT_LOAD maps the ELF header.
    mov 28(%esp), %eax
    lea 36(%esp,%eax,4), %esi
.Lenv:
    add $4, %esi
    cmpl $0, -4(%esi)
    jne .Lenv
.Laux:
    mov (%esi), %eax
    add $8, %esi
    test %eax, %eax
    jz .Lbad
    cmp $3, %eax                    # AT_PHDR
    jne .Laux
    mov -4(%esi), %ebp
    sub $52, %ebp
    call .Lpc
.Lpc:
    pop %eax
    lea __ehdr_start-.Lpc(%eax), %edx
    cmp %edx, %ebp
    jne .Lbad
    cmpl $0x464c457f, (%ebp)
    jne .Lbad
    cmpl $52, 28(%ebp)
    jne .Lbad
    lea .Lbase-.Lpc(%eax), %edx
    cmpl $0, (%edx)                 # Must still contain the zero link address.
    jne .Lbiased
    push %edx

    lea _DYNAMIC-.Lpc(%eax), %esi
    lea 128(%esi), %eax             # At most 16 Elf32_Dyn entries.
    push %eax
    xor %edi, %edi
    xor %ebx, %ebx
    xor %ecx, %ecx
    xor %edx, %edx
.Ldynamic:
    cmp (%esp), %esi
    jae .Lbad
    mov (%esi), %eax
    add $8, %esi
    test %eax, %eax
    jz .Lready
    cmp $17, %eax                   # DT_REL
    jne .Lsize
    mov -4(%esi), %edi
    jmp .Ldynamic
.Lsize:
    cmp $18, %eax                   # DT_RELSZ
    jne .Lent
    mov -4(%esi), %ebx
    jmp .Ldynamic
.Lent:
    cmp $19, %eax                   # DT_RELENT
    jne .Lcount
    mov -4(%esi), %ecx
    jmp .Ldynamic
.Lcount:
    cmp $0x6ffffffa, %eax           # DT_RELCOUNT is optional.
    jne .Ldynamic
    mov -4(%esi), %edx
    test %edx, %edx
    jz .Lbad
    jmp .Ldynamic

.Lready:
    add $4, %esp
    cmp $8, %ecx
    jne .Lbad
    test %edi, %edi
    jz .Lbad
    test $7, %ebx
    jnz .Lbad
    shr $3, %ebx
    jz .Lbad
    cmp $1024, %ebx
    ja .Lbad
    test %edx, %edx
    jz .Ltable
    cmp %ebx, %edx
    jne .Lbad
.Ltable:
    add %ebp, %edi
    jc .Lbad
    xor %edx, %edx
.Lrel:
    cmpl $8, 4(%edi)                # Symbol zero, type R_386_RELATIVE.
    jne .Lbad
    mov (%edi), %eax
    cmp %edx, %eax
    jbe .Lbad
    test $3, %eax
    jnz .Lbad
    mov %eax, %edx
    add %ebp, %eax
    jc .Lbad
    add %ebp, (%eax)
    add $8, %edi
    dec %ebx
    jnz .Lrel
    pop %eax
    cmp %ebp, (%eax)
    jne .Lbad

    pop %ebp
    pop %edi
    pop %esi
    pop %edx
    pop %ecx
    pop %ebx
    pop %eax
    jmp _start

.Lbiased:
    mov $126, %ebx
    jmp .Lexit
.Lbad:
    mov $127, %ebx
.Lexit:
    mov $1, %eax
    int $0x80
    ud2
.size _xos_pie_start, .-_xos_pie_start

.data
.balign 4
.Lbase:
    .long __ehdr_start
.section .note.GNU-stack,"",@progbits
