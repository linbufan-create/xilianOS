// SPDX-License-Identifier: GPL-3.0-only
// Put a second executable copy named child under /ram and run linux :uart /ram.
// On Linux use ./parent /absolute/private/directory linux with a distinct copy.
// Both images run at the same VA. A successful execve must never return here.
#include "tools/tool.h"

#define CHECK(x) do { if (!(x)) return __LINE__; } while (0)
#define EXEC(path,av,ev) call(11, PTR(path), PTR(av), PTR(ev))
#define CLOSE(fd) call(6, fd, 0, 0)
#define FD_FLAGS(fd) call(55, fd, 1, 0)
#define CHILD "../child"
#define WORK ".xos-exec"
#define PAGE 4096u
#define HIGH 0x77f000u

static volatile u32 marker;
extern void _start(void);

static int equal(const char *p, const char *s) {
  if (!p) return 0;
  while (*p && *p == *s) { ++p; ++s; }
  return *p == *s;
}

static u32 map(void) {
  u32 nr = 192;
  __asm__ volatile("pushl %%ebp\n xorl %%ebp, %%ebp\n int $0x80\n popl %%ebp"
                   : "+a"(nr) : "b"(HIGH), "c"(PAGE), "d"(3), "S"(0x22), "D"(-1)
                   : "cc", "memory");
  return nr;
}

static int replaced(int argc, char **argv) {
  CHECK(!marker && !(PTR(argv-1) & 15));
  CHECK(argc == 5 && equal(argv[0], "renamed") && equal(argv[1], "two words"));
  CHECK(equal(argv[2], "") && equal(argv[3], "on stack") && !argv[5]);
  int host = equal(argv[4], "linux");
  CHECK(host || equal(argv[4], "/ram"));
  char **env = argv + argc + 1;
  CHECK(equal(env[0], "ONE=1") && equal(env[1], "TWO=a b") && !env[2]);
  u32 *aux = (u32 *)(env + 3);
  unsigned found = 0;
  for (unsigned i = 0; i < 64 && aux[0]; ++i, aux += 2) {
    if (aux[0] == 3 && aux[1] == 0x100034) found |= 1;
    if (aux[0] == 5 && aux[1] == *(unsigned short *)0x10002c) found |= 2;
    if (aux[0] == 9 && aux[1] == PTR(_start)) found |= 4;
    if (aux[0] == 31 && equal((const char *)aux[1], CHILD)) found |= 8;
  }
  CHECK(found == 15 && !aux[0] && !aux[1]);
  CHECK(call(60, 0022, 0, 0) == 0077);
  CHECK(FD_FLAGS(3) == -9 && !FD_FLAGS(4) && !FD_FLAGS(5));
  CHECK(FD_FLAGS(6) == -9 && FD_FLAGS(7) == -9 && FD_FLAGS(8) == -9 && FD_FLAGS(9) == -9);
  // The two surviving dup aliases share an offset even after the original
  // descriptor, an independent open file and the directory were closed.
  u32 record[2];
  CHECK(call(3, 4, PTR(record), 4) == 4 && call(3, 5, PTR(record+1), 4) == 4);
  CHECK(record[0] == (u32)call(20, 0, 0, 0));
  if (!host) {
    CHECK(record[1] == (u32)call(45, 0, 0, 0));
    u32 desc[4];
    desc[0] = 6;
    int rc = call(244, PTR(desc), 0, 0);
    CHECK(rc == -38 || (!rc && !desc[1] && !desc[2] && desc[3] == 0x28));
  }
  CHECK(call(33, HIGH, 0, 0) == -14);
  CHECK(map() == HIGH && !*(volatile char *)HIGH);
  CHECK(!CLOSE(4) && !CLOSE(5));
  CHECK(!call(10, PTR("data"), 0, 0));
  CHECK(!call(12, PTR(".."), 0, 0) && !call(40, PTR(WORK), 0, 0));
  out("i386 execve OK\n");
  return 0;
}

int tool_main(int argc, char **argv) {
  if (equal(argv[0], "renamed")) return replaced(argc, argv);
  if (argc == 1 && !argv[0][0]) {
    CHECK(!argv[1] && !argv[2]);
    const u32 *aux = (const u32 *)(argv+3);
    while (*aux && *aux != 31) aux += 2;
    CHECK(*aux && equal((const char *)aux[1], "/ram/child"));
    out("i386 execve empty OK\n");
    return 0;
  }
  if (argc == 2 && option(argv[1], 'l')) {
    // EXECINIT -l adds padding. A live high mapping forbids using that
    // range as ELF scratch until the caller explicitly gives it up.
    CHECK(map() == HIGH);
    *(volatile u32 *)HIGH = 0x12345678;
    CHECK(EXEC("/ram/child", 0, 0) == -12);
    CHECK(*(volatile u32 *)HIGH == 0x12345678);
    CHECK(!call(91, HIGH, PAGE, 0));
    EXEC("/ram/child", 0, 0);
    return 98;
  }
  int host = argc == 3 && equal(argv[2], "linux");
  CHECK(host || (argc == 2 && equal(argv[1], "/ram")));
  const char *args[6], *env[3];
  args[0] = "renamed";
  args[1] = (char *)HIGH;
  args[2] = "";
  args[3] = 0;
  args[4] = host ? argv[2] : argv[1];
  args[5] = 0;
  env[0] = "ONE=1";
  env[1] = "TWO=a b";
  env[2] = 0;
  int rc = EXEC("", argv, env);
  if (rc == -38) {
    out("i386 execve ENOSYS\n");
    return 77;
  }
  CHECK(rc == -2 && !call(12, PTR(argv[1]), 0, 0));
  CHECK(!call(39, PTR(WORK), 0700, 0) && !call(12, PTR(WORK), 0, 0));
  call(60, 0077, 0, 0);
  marker = 7;
  u32 old = call(45, 0, 0, 0);
  CHECK((u32)call(45, old + PAGE, 0, 0) == old + PAGE);
  CHECK(map() == HIGH);
  for (unsigned i = 0; i < sizeof "two words"; ++i)
    ((char *)HIGH)[i] = "two words"[i];
  char text[sizeof "on stack"];
  for (unsigned i = 0; i < sizeof text; ++i) text[i] = "on stack"[i];
  args[3] = text;

  u32 desc[4];
  desc[0] = (u32)-1;
  desc[1] = HIGH;
  desc[2] = 0xfffff;
  desc[3] = 0x51;
  int tls = host ? -38 : call(243, PTR(desc), 0, 0);
  CHECK(tls == -38 || (!tls && desc[0] == 6));

  CHECK(call(5, PTR("data"), 0x800c2, 0600) == 3);
  u32 record[3];
  record[0] = 0;
  record[1] = call(20, 0, 0, 0);
  record[2] = old;
  CHECK(call(4, 3, PTR(record), sizeof record) == sizeof record);
  CHECK(call(19, 3, 4, 0) == 4);
  CHECK(call(41, 3, 0, 0) == 4 && call(41, 4, 0, 0) == 5);
  CHECK(call(55, 4, 1030, 6) == 6);
  CHECK(EXEC("missing", args, env) == -2 && EXEC(".", args, env) == -13);
  CHECK(EXEC(1, args, env) == -14 && EXEC(CHILD, 1, env) == -14);
  CHECK(EXEC(CHILD, args, 1) == -14);
  const char *bad[] = {(const char *)1, 0};
  CHECK(EXEC(CHILD, bad, env) == -14 && EXEC(CHILD, args, bad) == -14);
  CHECK(call(5, PTR("bad"), 0xc2, 0600) == 7);
  CHECK(call(4, 7, PTR("bad"), 3) == 3 && !CLOSE(7));
  CHECK(EXEC("bad", args, env) == -13);
  CHECK(!call(15, PTR("bad"), 0700, 0));
  CHECK(EXEC("bad", args, env) == -8 && !call(10, PTR("bad"), 0, 0));
  CHECK(call(5, PTR(CHILD), 1, 0) == 7);
  CHECK(EXEC(CHILD, args, env) == -26 && !CLOSE(7));
  if (!host) {
    // A vector word is four bytes even when the low bytes are zero.
    CHECK(EXEC(CHILD, old+PAGE-2, env) == -14);
    CHECK(EXEC(CHILD, args, old+PAGE-1) == -14);
    const char *many[18];
    for (int i = 0; i < 17; ++i) many[i] = "x";
    many[17] = 0;
    CHECK(EXEC(CHILD, many, env) == -7 && EXEC(CHILD, args, many) == -7);
    // Require a terminator before reaching a hole, then exhaust the page
    // with a single valid string plus the other vectors and auxiliary data.
    *(volatile char *)(old+PAGE-1) = 'a';
    bad[0] = (const char *)(old+PAGE-1);
    CHECK(EXEC(CHILD, args, bad) == -14);
    for (unsigned i = 0; i < PAGE-1; ++i) ((volatile char *)old)[i] = 'a';
    *(volatile char *)(old+PAGE-1) = 0;
    bad[0] = (const char *)old;
    CHECK(EXEC(CHILD, bad, env) == -7);
  }
  CHECK(marker == 7 && (u32)call(45, 0, 0, 0) == old + PAGE);
  CHECK(equal((char *)HIGH, "two words") && call(33, HIGH, 0, 0) == -2);
  if (!tls) {
    desc[1] = 0;
    CHECK(!call(244, PTR(desc), 0, 0) && desc[1] == HIGH);
  }
  CHECK(call(19, 5, 0, 1) == 4 && FD_FLAGS(3) == 1 && FD_FLAGS(6) == 1);
  // Occupy all four VFS slots. Exec must not consume a user descriptor.
  CHECK(call(5, PTR("."), 0x90000, 0) == 7);
  CHECK(call(5, PTR("data"), 0, 0) == 8 && !call(55, 8, 2, 1));
  CHECK(call(5, PTR(CHILD), 0x80000, 0) == 9);
  EXEC(CHILD, args, env);
  return error("execve returned\n", 99);
}
