// SPDX-License-Identifier: GPL-3.0-only
// Host only. The real kernel uses the SDK version of tn20.h instead.
#ifndef TEST_PORTS_H
#define TEST_PORTS_H
#include <stdint.h>
uint8_t tn20_in(uint16_t port);
void tn20_out(uint16_t port, uint8_t data);
void tn20_putc(char ch);
#endif
