// SPDX-License-Identifier: GPL-3.0-only
// Build from the repository root after EXEC.ELF. For disposable test VMs only.
// A second copy is needed to test execve against a file with all VFS slots full.
#include "tools/tool.h"

__asm__(".pushsection .rodata\n"
        "child:\n"
        ".incbin \"build/EXEC.ELF\"\n"
        "child_end:\n"
        ".popsection\n");
extern const unsigned char child[], child_end[];

int tool_main(int argc, char **argv) {
  int fd = call(5, PTR("/ram/child"), 0xc1, 0700);
  if (fd < 0) return 1;
  int size = PTR(child_end) - PTR(child);
  if (call(4, fd, PTR(child), size) != size) return 2;
  if (argc == 2 && option(argv[1], 'l')) {
    // Non-loadable padding crosses the low 128 KiB ELF staging boundary.
    static const char tail[4096];
    for (int i = 0; i < 32; ++i)
      if (call(4, fd, PTR(tail), sizeof tail) != sizeof tail) return 3;
  }
  if (call(6, fd, 0, 0)) return 4;
  out("exec target ready\n");
  return 0;
}
