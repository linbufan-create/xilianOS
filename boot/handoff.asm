; SPDX-License-Identifier: GPL-3.0-only
; Execute outside both the loader and the validated payload.
bits 32
org 0x80000
    mov esi,0x40010
    mov edi,0x2000
    mov ecx,[0x40008]
.copy:
    mov al,[esi]
    mov [edi],al
    inc esi
    inc edi
    dec ecx
    jnz .copy
    mov esp,0x800000
    jmp 0x2000
