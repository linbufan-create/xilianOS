// SPDX-License-Identifier: GPL-3.0-only
// Runs as a normal ELF on the synthetic FAT32 volume in tests/fixture.c.
#include <stdio.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <errno.h>
#include <fcntl.h>
#include <unistd.h>
#include <dirent.h>
#include <sys/stat.h>

#define CHECK(expr) do { if (!(expr)) return __LINE__; } while (0)

int main(int argc, char **argv) {
  CHECK(argc == 1 && argv[0] && !argv[1]);
  char buf[80];
  const char *expect = "-2147483648 -0042 ABCD 4294967295 %";
  CHECK(snprintf(buf, sizeof buf, "%d %05i %X %u %%", INT32_MIN, -42, 0xabcdu,
                 UINT32_MAX) == (int)strlen(expect));
  CHECK(!strcmp(buf, expect));
  CHECK(snprintf(buf, 4, "%s%c", "abcd", 'e') == 5 && !strcmp(buf, "abc"));
  CHECK(snprintf(NULL, 0, "%04x", 7u) == 4);
  memmove(buf + 1, buf, 4);
  CHECK(!strcmp(buf, "aabc") && strchr(buf, 'b') == buf + 2);
  char *a = calloc(3, 16), *b = malloc(32), *guard = malloc(16);
  CHECK(a && b && guard && !((uintptr_t)a & 15) && !a[47]);
  uintptr_t original = (uintptr_t)a;
  free(a);
  free(b);
  a = malloc(80);
  CHECK((uintptr_t)a == original);
  strcpy(a, "preserve");
  CHECK(!realloc(a, SIZE_MAX) && errno == ENOMEM);
  a = realloc(a, 132);
  CHECK(a && !strcmp(a, "preserve"));
  free(guard);
  free(a);
  CHECK(!calloc(SIZE_MAX, 2) && errno == ENOMEM);

  struct stat st;
  CHECK(!stat("/", &st) && S_ISDIR(st.st_mode));
  CHECK(!stat("/message.txt", &st) && S_ISREG(st.st_mode) && st.st_size == 524);
  CHECK(stat("/absent", &st) == -1 && errno == ENOENT);
  CHECK(!opendir("message.txt") && errno == ENOTDIR);
  CHECK(!fopen("/", "r") && errno == EISDIR);
  CHECK(!fopen("message.txt", "w") && errno == EROFS);
  CHECK(open("message.txt", O_RDWR) == -1 && errno == EROFS);
  CHECK(lseek(0, 0, SEEK_CUR) == -1 && errno == ESPIPE);
  DIR *d = opendir("/");
  FILE *f = fopen("message.txt", "rb");
  int fd = open("MESSAGE.TXT", O_RDONLY);
  CHECK(d && f && fd >= 3);
  struct dirent *e = readdir(d);
  CHECK(e && e->d_type == DT_REG && !strcmp(e->d_name, "MESSAGE.TXT"));
  CHECK(!fwrite("Z", 1, 1, f) && ferror(f) && errno == EBADF);
  clearerr(f);
  CHECK(!fseek(f, 510, SEEK_SET) && fread(buf, 2, 3, f) == 3);
  CHECK(!memcmp(buf, "A\r\nxos", 6) && ftell(f) == 516);
  CHECK(!fseek(f, -6, SEEK_CUR) && fgets(buf, sizeof buf, f) == buf);
  CHECK(!strcmp(buf, "A\r\n") && ftell(f) == 513);
  CHECK(lseek(fd, 0, SEEK_CUR) == 0 && read(fd, buf, 1) == 1 && buf[0] == 'A');
  CHECK(lseek(fd, -2, SEEK_CUR) == -1 && errno == EINVAL);
  CHECK(lseek(fd, INT32_MAX, SEEK_CUR) == -1 && errno == EOVERFLOW);
  CHECK(lseek(fd, 0, SEEK_CUR) == 1 && !close(fd));
  CHECK(!fseek(f, 10, SEEK_END) && ftell(f) == 534);
  CHECK(fgetc(f) == EOF && feof(f) && !ferror(f));
  CHECK(!fseek(f, -5, SEEK_END) && !feof(f));
  CHECK(fread(buf, 2, 3, f) == 2 && !memcmp(buf, "hello", 5) && feof(f));
  rewind(f);
  CHECK(!feof(f) && fgetc(f) == 'A');
  CHECK(!fread(buf, SIZE_MAX, 2, f) && ferror(f) && errno == EOVERFLOW);
  clearerr(f);
  CHECK(!ferror(f) && !fclose(f));
  errno = 0;
  int count = 1;
  while (readdir(d)) ++count;
  CHECK(count == 7 && !errno && !closedir(d));
  f = fopen("empty.txt", "r");
  CHECK(f && fgetc(f) == EOF && feof(f) && !ferror(f) && !fclose(f));
  f = fopen("broken.txt", "r");
  CHECK(f && fgetc(f) == EOF && ferror(f) && !feof(f) && errno == EIO);
  CHECK(!fclose(f));
  // Exercise both mounts through one descriptor table, including exit cleanup.
  const char *path = "/ram/work/log";
  CHECK(!mkdir("/ram/work", 0755));
  CHECK(mkdir("/ram/work", 0755) == -1 && errno == EEXIST);
  CHECK(unlink("/sd/message.txt") == -1 && errno == EROFS);
  CHECK(mkdir("/ramdisk", 0755) == -1 && errno == EROFS);
  CHECK(!fopen("/ram/../unsafe", "w") && errno == EINVAL);
  f = fopen(path, "w+b");
  CHECK(f && !fseek(f, 4094, SEEK_SET));
  CHECK(fwrite("ABCD", 2, 2, f) == 2 && ftell(f) == 4098);
  CHECK(!fseek(f, -6, SEEK_CUR) && fread(buf, 1, 6, f) == 6);
  CHECK(!memcmp(buf, "\0\0ABCD", 6));
  CHECK(!stat(path, &st) && (st.st_mode & 0222) && st.st_size == 4098);
  CHECK(unlink(path) == -1 && errno == EBUSY);
  CHECK(rmdir("/ram/work") == -1 && errno == ENOTEMPTY);
  CHECK(open(path, O_CREAT | O_EXCL | O_WRONLY, 0600) == -1 && errno == EEXIST);
  FILE *a_stream = fopen(path, "ab+");
  fd = open("/sd/message.txt", O_RDONLY);
  d = opendir("/ram/work");
  CHECK(a_stream && fd >= 3 && d);
  CHECK(open(path, O_WRONLY | O_TRUNC) == -1 && errno == EMFILE);
  e = readdir(d);
  CHECK(e && !strcmp(e->d_name, "log") && !readdir(d));
  CHECK(read(fd, buf, 1) == 1 && buf[0] == 'A');
  CHECK(!fseek(a_stream, 0, SEEK_SET) && fprintf(a_stream, "%s", "XY") == 2);
  CHECK(ftell(a_stream) == 4100 && ftell(f) == 4098 && fgetc(f) == 'X');
  CHECK(!close(fd) && !closedir(d) && !fclose(a_stream) && !fclose(f));
  CHECK(!unlink(path) && !rmdir("/ram/work"));
  f = fopen("/ram/persist", "w");
  CHECK(f && fputs("across launches", f) == 0);
  puts("VFS RAMFS PASS");

  CHECK(fgets(buf, sizeof buf, stdin) && !strcmp(buf, "libc input\n"));
  CHECK(fprintf(stderr, "stdin %s", buf) == 17);
  puts("LIBC PASS");
  return 0;
}
