// SPDX-License-Identifier: GPL-3.0-only
#ifndef XOS_IDT_H
#define XOS_IDT_H
#include <stdint.h>

int idt_available(void);
void idt_begin(void (*syscall)(void), int probe);
void idt_end(void);
#endif
