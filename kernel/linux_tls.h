// SPDX-License-Identifier: GPL-3.0-only
#ifndef XOS_LINUX_TLS_H
#define XOS_LINUX_TLS_H
#include <stdint.h>

#ifndef XOS_PC
int compact_tls_available(void);
#endif

int linux_set_thread_area(uint32_t heap, uint32_t addr);
int linux_get_thread_area(uint32_t heap, uint32_t addr);
void linux_tls_reset(void);
void linux_tls_fork(void);
void linux_tls_resume(void);
void linux_tls_switch(void);
#endif
