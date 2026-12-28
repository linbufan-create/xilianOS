// SPDX-License-Identifier: GPL-3.0-only
// Static i386 startup. No host environment or invented random bytes.
#include "linux_stack.h"
#include <string.h>

enum {
  AT_NULL = 0, AT_PHDR = 3, AT_PHENT = 4, AT_PHNUM = 5, AT_PAGESZ = 6,
  AT_BASE = 7, AT_FLAGS = 8, AT_ENTRY = 9, AT_UID = 11, AT_EUID = 12,
  AT_GID = 13, AT_EGID = 14, AT_PLATFORM = 15, AT_HWCAP = 16,
  AT_SECURE = 23, AT_EXECFN = 31
};

static uint32_t put_string(uint32_t *page, unsigned *top, const char *s) {
  unsigned n = 0;
  if (!s) return 0;
  do {
    if (n == *top) return 0;
  } while (s[n++]);
  *top -= n;
  memcpy((uint8_t *)page + *top, s, n);
  return LINUX_STACK_PAGE + *top;
}

uint32_t linux_stack(uint32_t *page, const struct elf32_info *info,
                     int argc, const char *const *argv, const char *executable) {
  if (argc < 1 || argc > 8 || !info->phdr || !info->phnum) return 0;
  memset(page, 0, LINUX_PAGE_SIZE);
  unsigned top = LINUX_PAGE_SIZE;
  uint32_t execfn = put_string(page, &top, executable ? executable : argv[0]);
  uint32_t platform = put_string(page, &top, "i386");
  uint32_t env[] = {
#ifdef XOS_PC
    put_string(page, &top, "PATH=/ram/bin:/ram"),
    put_string(page, &top, "HOME=/ram"),
#else
    put_string(page, &top, "PATH=/ram:/sd"),
    put_string(page, &top, "HOME=/"),
#endif
    put_string(page, &top, "LANG=C"), 0
  };
  if (!execfn || !platform || !env[0] || !env[1] || !env[2]) return 0;
  uint32_t args[9];
  args[argc] = 0;
  for (int i = argc - 1; i >= 0; --i) {
    args[i] = put_string(page, &top, argv[i]);
    if (!args[i]) return 0;
  }

  // These are process-local identities in a single-user system.
  uint32_t aux[] = {
    AT_PHDR, info->phdr, AT_PHENT, 32, AT_PHNUM, info->phnum,
    AT_PAGESZ, LINUX_PAGE_SIZE, AT_BASE, 0, AT_FLAGS, 0, AT_ENTRY, info->entry,
    AT_UID, LINUX_ID, AT_EUID, LINUX_ID, AT_GID, LINUX_ID, AT_EGID, LINUX_ID,
    AT_PLATFORM, platform, AT_HWCAP, 0, AT_SECURE, 0,
    AT_EXECFN, execfn, AT_NULL, 0
  };
  unsigned bytes = (argc + 2) * 4 + sizeof env + sizeof aux;
  if (bytes > top) return 0;
  unsigned off = (top - bytes) & ~15u;
  uint32_t *sp = page + off / 4;
  *sp++ = argc;
  memcpy(sp, args, (argc + 1) * 4);
  sp += argc + 1;
  memcpy(sp, env, sizeof env);
  memcpy(sp + sizeof env / 4, aux, sizeof aux);
  return LINUX_STACK_PAGE + off;
}
