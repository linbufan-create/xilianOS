// SPDX-License-Identifier: GPL-3.0-only
#ifndef XOS_RUN_H
#define XOS_RUN_H
#include <stdint.h>
int receive_elf(const uint8_t **image, uint32_t *size);
// Nonzero after entering the program, independent of its exit status.
int run_app(char *args, int linux_abi, const char *executable);
int pkg_shell(char *line);
void pkg_help(void);
#endif
