// SPDX-License-Identifier: GPL-3.0-only
// Build with scripts/build_app.ps1 -Libc -Source apps/libdemo.c -Output build/LIBC.ELF
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <dirent.h>
#include <sys/stat.h>
#include <errno.h>

int main(int argc, char **argv) {
  char *msg = malloc(32);
  if (!msg) return 1;
  strcpy(msg, "Xilian libc");
  printf("%s: %u characters\n", msg, (unsigned)strlen(msg));
  free(msg);
  if (argc == 1) return 0;
  struct stat st;
  if (stat(argv[1], &st)) return errno;
  if (S_ISDIR(st.st_mode)) {
    DIR *dir = opendir(argv[1]);
    if (!dir) return errno;
    errno = 0;
    struct dirent *ent;
    for (int i = 0; i < 128 && (ent = readdir(dir)); ++i)
      printf("%c %s\n", ent->d_type == DT_DIR ? 'd' : '-', ent->d_name);
    int error = errno;
    closedir(dir);
    return error;
  }
  FILE *f = fopen(argv[1], "rb");
  if (!f) return errno;
  char buf[64];
  size_t n = fread(buf, 1, sizeof buf, f);
  if (ferror(f)) return errno;
  printf("size=%u read=%u position=%d\n", st.st_size, (unsigned)n, (int)ftell(f));
  if (n) {
    if (fseek(f, 0, SEEK_SET)) return errno;
    if (fgetc(f) != (unsigned char)buf[0]) return EIO;
  }
  if (fseek(f, 0, SEEK_END)) return errno;
  printf("end=%d\n", (int)ftell(f));
  return fclose(f) ? errno : 0;
}
