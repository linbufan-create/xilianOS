// SPDX-License-Identifier: GPL-3.0-only
// In-process TinyCC for trusted, local i386 inputs. No external assembler or ld.
#include "tcc.h"
void *xt_malloc(size_t);
void *xt_realloc(void *, size_t);
void xt_free(void *);
// XilianOS file reads may stop after 4096 bytes even before EOF.
static int read_section(int fd, unsigned char *data, size_t size) {
  while (size) {
    ssize_t count = read(fd, data, size);
    if (count <= 0) return -1;
    data += count;
    size -= count;
  }
  return 0;
}

#include "libtcc.c"

int main(int argc, char **argv) {
  int object = argc > 1 && !strcmp(argv[1], "-c");
  int out = 1 + object;
  if (argc < out + 2 || (object && argc != out + 2) ||
      strncmp(argv[out], "/ram/", 5) || strstr(argv[out], "..")) {
    puts("Usage: xtcc [-c] /ram/output input.c [input.s ...]");
    return 2;
  }
  TCCState *s = tcc_new();
  if (!s) return 1;
  tcc_set_options(s, "-nostdlib -nostdinc -static -DXLC_LINUX_FS=1");
  if (!object) tcc_set_options(s, "-Wl,-Ttext=0x100080");
  tcc_define_symbol(s, "_Noreturn", ""); // C11 spelling in the XilianOS headers.
  tcc_add_include_path(s, "/ram/inc");
  int rc = tcc_set_output_type(s, object ? TCC_OUTPUT_OBJ : TCC_OUTPUT_EXE);
  for (int i = out + 1; !rc && i < argc; ++i) {
    rc = tcc_add_file(s, argv[i]);
    s->filetype = 0; // libtcc 0.9.27 remembers the previous extension.
  }
  if (!rc && !object) rc = tcc_add_file(s, "/ram/xlib.o");
  if (!rc) rc = tcc_output_file(s, argv[out]);
  tcc_delete(s);
  if (!rc) puts(object ? "Object OK" : "Linked ELF32");
  return rc != 0;
}
