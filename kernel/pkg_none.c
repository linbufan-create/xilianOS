// SPDX-License-Identifier: GPL-3.0-only
// Keep the optional catalog out of the legacy compressed pROM image.
#include "app.h"
#include "console.h"

int receive_elf(const uint8_t **image, uint32_t *size) {
  (void)image;
  (void)size;
  con_puts("UART ELF unavailable\r\n");
  return 0;
}

int pkg_shell(char *line) { (void)line; return 0; }
void pkg_help(void) {}
