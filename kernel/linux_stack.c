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

int linux_stack_plan(struct linux_initial *plan, uint32_t *page,
                     int argc, const char *const *argv, int envc,
                     const char *const *envp, const char *executable) {
  if (argc < 1 || argc > LINUX_VECTOR_MAX || envc < 0 || envc > LINUX_VECTOR_MAX) return 0;
  memset(page, 0, LINUX_PAGE_SIZE);
  unsigned top = LINUX_PAGE_SIZE;
  uint32_t execfn = put_string(page, &top, executable);
  uint32_t platform = put_string(page, &top, "i386");
  if (!execfn || !platform) return 0;
  uint32_t words[2 * LINUX_VECTOR_MAX + 3];
  words[0] = argc;
  words[argc+1] = words[argc+envc+2] = 0;
  for (int i = envc-1; i >= 0; --i) {
    words[argc+2+i] = put_string(page, &top, envp[i]);
    if (!words[argc+2+i]) return 0;
  }
  for (int i = argc-1; i >= 0; --i) {
    words[1+i] = put_string(page, &top, argv[i]);
    if (!words[1+i]) return 0;
  }

  uint32_t aux[] = {
    AT_PHDR, 0, AT_PHENT, 32, AT_PHNUM, 0,
    AT_PAGESZ, LINUX_PAGE_SIZE, AT_BASE, 0, AT_FLAGS, 0, AT_ENTRY, 0,
    AT_UID, LINUX_ID, AT_EUID, LINUX_ID, AT_GID, LINUX_ID, AT_EGID, LINUX_ID,
    AT_PLATFORM, platform, AT_HWCAP, 0, AT_SECURE, 0,
    AT_EXECFN, execfn, AT_NULL, 0
  };
  unsigned count = argc + envc + 3;
  unsigned bytes = count * 4 + sizeof aux;
  if (bytes > top) return 0;
  unsigned off = (top - bytes) & ~15u;
  uint32_t *sp = page + off / 4;
  memcpy(sp, words, count * 4);
  plan->aux = sp + count;
  memcpy(plan->aux, aux, sizeof aux);
  plan->sp = LINUX_STACK_PAGE + off;
  return 1;
}

void linux_stack_bind(const struct linux_initial *plan, const struct elf32_info *info) {
  for (uint32_t *p = plan->aux; *p; p += 2) {
    if (*p == AT_PHDR) p[1] = info->phdr;
    if (*p == AT_PHNUM) p[1] = info->phnum;
    if (*p == AT_ENTRY) p[1] = info->entry;
  }
}

uint32_t linux_stack(uint32_t *page, const struct elf32_info *info,
                     int argc, const char *const *argv, const char *executable) {
  if (argc < 1 || argc > 8 || !info->phdr || !info->phnum) return 0;
  static const char *const env[] = {
#ifdef XOS_PC
    "PATH=/ram/bin:/ram", "HOME=/ram",
#else
    "PATH=/ram:/sd", "HOME=/",
#endif
    "LANG=C"
  };
  struct linux_initial plan;
  if (!linux_stack_plan(&plan, page, argc, argv, 3, env, executable ? executable : argv[0]))
    return 0;
  linux_stack_bind(&plan, info);
  return plan.sp;
}
