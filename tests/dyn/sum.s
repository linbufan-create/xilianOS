# SPDX-License-Identifier: GPL-3.0-only
# Two independent exports in libsum.so. sum follows the i386 cdecl ABI.
.text
.globl sum
.type sum,@function
sum:
    movl 4(%esp), %eax
    addl 8(%esp), %eax
    ret
.size sum, . - sum

.section .rodata
.balign 4
.globl bias
.type bias,@object
bias:
    .long 35
.size bias, . - bias
.section .note.GNU-stack,"",@progbits
