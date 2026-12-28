# SPDX-License-Identifier: GPL-3.0-only
# Linux i386 PIE. Resolve an object through the GOT and a function through
# the PLT. The only runtime input is the digit in the initial argv[1].
.text
.globl _start
.type _start,@function
_start:
    cmpl $2, (%esp)
    jne .Lbad
    movl 8(%esp), %ecx
    movzbl (%ecx), %eax
    subl $48, %eax
    cmpl $9, %eax
    ja .Lbad
    cmpb $0, 1(%ecx)
    jne .Lbad

    # i386 PLT entries address the GOT through EBX.
    call .Lpc
.Lpc:
    popl %ebx
    addl $_GLOBAL_OFFSET_TABLE_+(. - .Lpc), %ebx
    movl bias@GOT(%ebx), %ecx
    subl $8, %esp
    pushl (%ecx)
    pushl %eax
    call sum@PLT
    addl $16, %esp

    # Convert the returned integer to two decimal digits.
    xorl %edx, %edx
    movl $10, %ecx
    divl %ecx
    addb $48, %al
    addb $48, %dl
    movl .Lbuffer@GOTOFF(%ebx), %ecx
    movb %al, 8(%ecx)
    movb %dl, 9(%ecx)
    movl $4, %eax
    movl $1, %ebx
    movl $11, %edx
    int $0x80
    cmpl $11, %eax
    jne .Lexit
    xorl %ebx, %ebx
    jmp .Lexit
.Lbad:
    movl $2, %ebx
.Lexit:
    movl $1, %eax
    int $0x80
.size _start, . - _start

.data
.balign 4
.Lbuffer: .long .Lline
.Lline: .ascii "dynamic 00\n"
.section .note.GNU-stack,"",@progbits
