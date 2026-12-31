; SPDX-License-Identifier: GPL-3.0-only
; Execute outside both the loader and the validated payload.
bits 32
org 0x80000
%ifndef XOS_STAGE
%define XOS_STAGE 0x40000
%endif
    mov esi,XOS_STAGE+16
    mov edi,0x2000
    mov ecx,[XOS_STAGE+8]
.copy:
    mov al,[esi]
    mov [edi],al
    inc esi
    inc edi
    dec ecx
    jnz .copy
    mov esp,0x800000
    jmp 0x2000
