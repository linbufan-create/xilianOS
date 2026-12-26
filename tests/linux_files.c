// SPDX-License-Identifier: GPL-3.0-only
// Standalone i386 checks. Pass a private directory as argv[1]; use argv[2]
// only for the read-only synthetic /sd volume with MESSAGE.TXT.
typedef unsigned u32;
typedef unsigned char u8;
#define PTR(v) ((u32)(v))
static inline int call(int nr, u32 a, u32 b, u32 c) {
  __asm__ volatile("int $0x80" : "+a"(nr) : "b"(a), "c"(b), "d"(c) : "cc", "memory");
  return nr;
}
static inline int seek64(int fd, u32 *out) {
  int nr = 140;
  __asm__ volatile("int $0x80" : "+a"(nr) : "b"(fd), "c"(-1), "d"(-2),
                   "S"(out), "D"(2) : "cc", "memory");
  return nr;
}
#define CHECK(x) do { if (!(x)) return __LINE__; } while (0)
#define OPEN(path, flags) call(5, PTR(path), flags, 0600)
#define CLOSE(fd) call(6, fd, 0, 0)
#define READ(fd, n) call(3, fd, PTR(data), n)
#define WRITE(fd, s) call(4, fd, PTR(s), sizeof(s)-1)
#define SEEK(fd, delta, origin) call(19, fd, delta, origin)
static u8 data[512], st[100], fst[100];
static char name[160];
static u32 get16(const u8 *p) { return p[0] | (p[1] << 8); }
static u32 get32(const u8 *p) { return get16(p) | (get16(p+2) << 16); }
static int same(const u8 *p, const char *s) {
  while (*s && *s == *p) { ++s; ++p; }
  return !*s && !*p;
}

static int listing(int fd, int wide, const char *target, u32 ino) {
  unsigned n = 0, loops = 0;
  int nr = wide ? 220 : 141;
  CHECK(call(nr, fd, PTR(data), 1) == -22);
  int rc;
  do {
    CHECK(++loops < 40);
    rc = call(nr, fd, PTR(data), 48);
    CHECK(rc >= 0 && rc <= 48);
    for (int i = 0; i < rc;) {
      u8 *p = data + i;
      unsigned len = get16(p + (wide ? 16 : 8));
      CHECK(len >= (wide ? 24u : 16u) && !(len & (wide ? 7 : 3)) && len <= (unsigned)(rc-i));
      u8 *s = p + (wide ? 19 : 10);
      if (same(s, target)) {
        CHECK(get32(p) == ino && p[wide ? 18 : len - 1] == 8);
        ++n;
      }
      i += len;
    }
  } while (rc);
  CHECK(n == 1 && !call(nr, fd, PTR(data), 48));
  return 0;
}

int check_files(int argc, char **argv) {
  CHECK(argc == 2 || argc == 3);
  if (argc == 3 && same((const u8 *)argv[2], "readonly")) {
    // Never print content, create or change a file on the physical card.
    int fd = OPEN(argv[1], 0);
    CHECK(fd == 3);
    CHECK(!call(106, PTR(argv[1]), PTR(st), 0));
    CHECK(!call(108, fd, PTR(fst), 0));
    CHECK(get32(st+4) == get32(fst+4) && get32(st+20) == get32(fst+20));
    unsigned size = get32(st+20);
    CHECK(SEEK(fd, 0, 2) == (int)size && !READ(fd, 1));
    CHECK(!SEEK(fd, 0, 0) && READ(fd, 1) == (size ? 1 : 0));
    u32 vec[] = {PTR(data), 1, PTR(data + 1), 3};
    CHECK(!SEEK(fd, 0, 0));
    CHECK(call(145, fd, PTR(vec), 2) == (int)(size < 4 ? size : 4));
    CHECK(!CLOSE(fd));
    CHECK(WRITE(1, "i386 readonly OK\n") == 17);
    return 0;
  }
  int sd = argc == 3;
  const char *leaf = sd ? "MESSAGE.TXT" : "stage2";
  unsigned i = 0;
  while (argv[1][i] && i < 128) { name[i] = argv[1][i]; ++i; }
  CHECK(i && i < 128);
  name[i++] = '/';
  for (unsigned j = 0; leaf[j]; ++j) name[i++] = leaf[j];
  name[i] = 0;
  int fd = OPEN(name, sd ? 0 : 0xc2);
  CHECK(fd == 3);
  if (!sd) CHECK(WRITE(fd, "abcdef") == 6);
  unsigned size = sd ? 524 : 6;
  st[64] = fst[64] = 0xab;
  CHECK(!call(106, PTR(name), PTR(st), 0));
  CHECK(!call(108, fd, PTR(fst), 0));
  CHECK(st[64] == 0xab && fst[64] == 0xab);
  CHECK((get16(st+8) & 0170000) == 0100000 && get16(st+8) == get16(fst+8));
  CHECK(get32(st+20) == size && get32(fst+20) == size);
  unsigned ino = get32(st+4);
  CHECK(ino && ino == get32(fst+4));
  st[96] = fst[96] = 0xbe;
  CHECK(!call(195, PTR(name), PTR(st), 0));
  CHECK(!call(197, fd, PTR(fst), 0));
  CHECK(st[96] == 0xbe && fst[96] == 0xbe);
  CHECK(get32(st+88) == ino && get32(fst+88) == ino);
  CHECK(get32(st+44) == size && get32(fst+44) == size && !get32(st+48));
  CHECK(call(108, fd, 0, 0) == -14);
  CHECK(call(141, fd, PTR(data), 48) == -20);
  CHECK(SEEK(fd, 1, 0) == 1 && SEEK(fd, -2, 1) == -22 && SEEK(fd, 0, 1) == 1);
  int alias = call(41, fd, 0, 0);
  CHECK(alias == 4 && READ(alias, 2) == 2 && SEEK(fd, 0, 1) == 3);
  CHECK(data[0] == (sd ? 'A' : 'b'));
  int other = OPEN(name, 0);
  CHECK(other == 5 && SEEK(other, 0, 1) == 0);
  CHECK(WRITE(other, "X") == -9);
  CHECK(call(63, -1, other, 0) == -9 && SEEK(other, 0, 1) == 0);
  CHECK(call(63, fd, other, 0) == other && SEEK(other, 0, 1) == 3);
  CHECK(call(63, fd, fd, 0) == fd);
  CHECK(call(330, fd, fd, 0) == -22);
  CHECK(call(330, fd, 9, 0x80000) == 9);
  CHECK(call(55, 9, 1, 0) == 1 && call(55, fd, 1, 0) == 0);
  CHECK(!CLOSE(9) && !CLOSE(other) && !CLOSE(fd));
  CHECK(CLOSE(fd) == -9 && call(108, fd, PTR(fst), 0) == -9);
  CHECK(SEEK(alias, -1, 2) == (int)size-1 && READ(alias, 4) == 1 && READ(alias, 1) == 0);
  u32 result[2] = {0, 1};
  CHECK(!seek64(alias, result) && result[0] == size-2 && !result[1]);
  if (sd) {
    u32 vec[] = {PTR(data), 2, PTR(data + 2), 2};
    CHECK(SEEK(alias, 510, 0) == 510 && call(145, alias, PTR(vec), 2) == 4);
    CHECK(data[0] == 'A' && data[1] == 13 && data[2] == 10 && data[3] == 'x');
    CHECK(SEEK(alias, 510, 0) == 510 && READ(alias, 4) == 4);
    CHECK(data[0] == 'A' && data[1] == 13 && data[2] == 10 && data[3] == 'x');
  } else {
    CHECK(!call(55, alias, 4, 1024));
    CHECK(WRITE(alias, "Z") == 1 && SEEK(alias, 0, 1) == 7);
  }
  int dir = OPEN(argv[1], 0x10000);
  CHECK(dir == 3);
  CHECK(!call(108, dir, PTR(fst), 0) && (get16(fst+8) & 0170000) == 0040000);
  CHECK(READ(dir, 1) == -21);
  int rc = listing(dir, 0, leaf, ino);
  if (rc) return rc;
  CHECK(!SEEK(dir, 0, 0));
  rc = listing(dir, 1, leaf, ino);
  if (rc) return rc;
  CHECK(!CLOSE(dir));
  if (!sd) {
    CHECK(!call(10, PTR(name), 0, 0));
    CHECK(call(106, PTR(name), PTR(st), 0) == -2);
    CHECK(!call(108, alias, PTR(fst), 0) && !get16(fst+10) && get32(fst+20) == 7);
    CHECK(!SEEK(alias, 0, 0) && READ(alias, 7) == 7 && data[6] == 'Z');
  }
  CHECK(!CLOSE(0));
  CHECK(call(41, alias, 0, 0) == 0 && !CLOSE(alias));
  CHECK(!call(108, 0, PTR(fst), 0) && !CLOSE(0));
  if (sd) CHECK(WRITE(1, "i386 FAT32 OK\n") == 14);
  else CHECK(WRITE(1, "i386 files OK\n") == 14);
  return 0;
}

__asm__(".global _start\n"
        "_start:\n"
        "  movl %esp, %edx\n"
        "  subl $8, %esp\n"
        "  leal 4(%edx), %eax\n"
        "  pushl %eax\n"
        "  pushl (%edx)\n"
        "  call check_files\n"
        "  movl %eax, %ebx\n"
        "  movl $1, %eax\n"
        "  int $0x80\n");
