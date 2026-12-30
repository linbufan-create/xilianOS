// SPDX-License-Identifier: GPL-3.0-only
// In-process TinyCC for trusted, local i386 inputs. No external assembler or ld.
#include "tcc.h"
#include "sdk_headers.h"

static int open_sdk(TCCState *s, const char *path) {
  if (strncmp(path, "/ram/inc/", 9)) return 0;
  for (unsigned i = 0; i < sizeof sdk_files / sizeof sdk_files[0]; ++i) {
    const struct sdk_file *entry = sdk_files + i;
    if (strcmp(path, entry->path)) continue;
    tcc_open_bf(s, path, entry->length);
    memcpy(file->buffer, entry->data, entry->length);
    return 1;
  }
  return 0;
}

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

static int option(TCCState *s, const char *arg) {
  if (arg[1] == 'I' && arg[2] == '/' && !strstr(arg, ".."))
    return tcc_add_include_path(s, arg + 2);
  if (arg[1] != 'D') return -1;
  const char *p = arg + 2;
  char name[64];
  unsigned n = 0;
  while (*p && *p != '=') {
    char c = *p++;
    if (n >= sizeof name - 1 || !(c == '_' || (c >= 'a' && c <= 'z') ||
        (c >= 'A' && c <= 'Z') || (n && c >= '0' && c <= '9'))) return -1;
    name[n++] = c;
  }
  if (!n || strchr(p, '\r') || strchr(p, '\n')) return -1;
  name[n] = 0;
  tcc_define_symbol(s, name, *p ? p + 1 : "1");
  return 0;
}

int main(int argc, char **argv) {
  int object = argc > 1 && !strcmp(argv[1], "-c");
  int out = 1 + object;
  int first = out + 1;
  while (first < argc && argv[first][0] == '-') ++first;
  if (first >= argc || (object && argc != first + 1) ||
      strncmp(argv[out], "/ram/", 5) || strstr(argv[out], "..")) {
    puts("Usage: xtcc [-c] /ram/output [-I/path] [-DNAME[=value]] input ...");
    return 2;
  }
  TCCState *s = tcc_new();
  if (!s) return 1;
  tcc_set_options(s, "-nostdlib -nostdinc -static -DXLC_LINUX_FS=1");
  if (!object) tcc_set_options(s, "-Wl,-Ttext=0x100080");
  tcc_define_symbol(s, "_Noreturn", ""); // C11 spelling in the XilianOS headers.
  // Keep SDK angle includes ahead of package-local compatibility headers
  // (e.g. unistd.h includes getopt.h). Quoted includes still search locally.
  tcc_add_include_path(s, "/ram/inc");
  for (int i = out + 1; i < first; ++i) {
    if (option(s, argv[i])) {
      puts("Invalid compiler option");
      tcc_delete(s);
      return 2;
    }
  }
  int rc = tcc_set_output_type(s, object ? TCC_OUTPUT_OBJ : TCC_OUTPUT_EXE);
  for (int i = first; !rc && i < argc; ++i) {
    rc = tcc_add_file(s, argv[i]);
    s->filetype = 0; // libtcc 0.9.27 remembers the previous extension.
  }
  if (!rc && !object) rc = tcc_add_file(s, "/ram/xlib.o");
  if (!rc) rc = tcc_output_file(s, argv[out]);
  tcc_delete(s);
  if (!rc) puts(object ? "Object OK" : "Linked ELF32");
  return rc != 0;
}
