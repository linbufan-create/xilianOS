# Explicit i386 dynamic linking with ld-xos

The experimental [ld-xos interpreter](../apps/tools/ld_xos.c) runs a
trusted, freestanding i386 position-independent executable (PIE) with one
shared library in the same directory. The `xosdyn` package contains all
three files. With the package installed under `/ram`, run this at the
XilianOS prompt.

```text
linux /ram/bin/ld-xos /ram/bin/dyn 7
dynamic 42
Exit 0
```

The kernel loads `ld-xos` as a static Linux i386 ELF. The interpreter then
opens `dyn` and `libsum.so` through the guest filesystem, resolves symbols
and jumps to the program. **Only run trusted files.** All three share the
kernel's privilege level and address space on XilianOS.

The [kernel ELF loader](../kernel/elf32.c) still rejects a direct launch
of an executable with `PT_INTERP`, including through `execve` or
`linux :uart`. The string `/lib/ld-linux.so.2` in the demo is checked by
`ld-xos`. XilianOS does not search for or load the GNU interpreter.
Programs that need glibc, a dynamic musl runtime or a normal Linux
distribution's library tree remain outside this profile.

## Build and inspect the package

Run from the repository root in PowerShell with Python 3, Clang, LLD
or Rust's bundled LLD, and GNU binutils available.

```powershell
python -B scripts/package_dyn.py
python -B tests/makepkg_i386.py --package xosdyn --check-only
readelf -lWd build/dyn
readelf -rW build/dyn
readelf -sW build/libsum.so
```

[package_dyn.py](../scripts/package_dyn.py) builds the interpreter and
calls [build_dyn.ps1](../scripts/build_dyn.ps1) for the two assembly
fixtures. It packages them locally using the project's
[package builder](../scripts/pacman_demo.py). The package is independent
of the AUR ports. The plain archive is
`build/xosdyn-1.0-1-i386.pkg.tar`. The serial tests send
`build/pm_xosdyn.elf`, a static program carrying that archive.

| Installed file | What to check |
| --- | --- |
| `bin/ld-xos` | A static i386 executable that the existing kernel can start |
| [`bin/dyn`](../tests/dyn/dyn.s) | A PIE with `DT_NEEDED` set to `libsum.so`, one input digit and an output buffer |
| [`bin/libsum.so`](../tests/dyn/sum.s) | A shared object exporting the integer `bias` with value 35 and the function `sum` |

The PIE uses all three supported [i386 relocation types](https://docs.oracle.com/cd/E19683-01/817-3677/chapter6-26/index.html). `R_386_RELATIVE`
adjusts the pointer to the output buffer. `R_386_GLOB_DAT` places the
address of `bias` in the global offset table. `R_386_JMP_SLOT` resolves
the call to `sum` through the procedure linkage table. Passing `4` instead
of `7` produces `dynamic 39`. The demo exits with status 2 on a non-digit
or more than one digit. A rejected PIE, dependency or relocation gives
an interpreter diagnostic and status 126.

## Reproduce the checks

### Emulated kernel

Build the full Tang kernel and the [pacman client](pacman.md) locally.
The following tests use Python Unicorn and open no physical serial port.

```powershell
pwsh -NoProfile -File scripts/build.ps1
pwsh -NoProfile -File scripts/stage_pacman.ps1 -BuildOnly
python -B tests/makepkg_i386.py --package xosdyn
python -B tests/dynamic_i386.py
```

The [package test](../tests/makepkg_i386.py) exercises installation,
execution and removal. The [interpreter test](../tests/dynamic_i386.py)
boots the kernel and stages files directly under `/ram` in its virtual
machine. It checks the UART transcript and `int 0x80` calls. Changing only
the library's `bias` to 51 gives `dynamic 58` for input 7. Restoring the
original files gives `dynamic 42` again.

The same test checks missing libraries, bad program headers, invalid
symbols, table bounds, relocation types, counts, addends and destinations.
A dependency name containing a slash must be rejected before a second
`open`. Corrupted inputs stay in the emulator. The script accepts an
optional directory containing `XilianOS.bin`, `ld-xos`, `dyn` and
`libsum.so`. Its success marker is `XILIANOS DYNAMIC I386 PASS 48`.

### Compact RTL and PC

After building the [compact UART probes](uart_elf.md#compact-rtl-replay)
and pacman as above, run `python -B tests/compact_uart.py --dyn-packages`.
This boots the kernel on the simulated compact CPU. For the separate PC
target, build the [GRUB ISO and package fixtures](grub_pc.md#exercise-real-package-operations)
and add `--dyn` to the QEMU test. Both tests install the package with
pacman, exercise the three inputs `7`, `4` and `x`, check all three files
with `pacman -Qkk` and remove the package.

### Tang Nano 20K

The same three inputs have been checked over USB serial on Tang Nano 20K.
To repeat that test, use the full kernel with [pacman already staged](pacman.md#start-a-session).
Leave the board at the idle shell or HD Files home screen and close other
serial clients. Replace `COM4` with the board port.

```powershell
pwsh -NoProfile -File tests/makepkg_live.ps1 -Port COM4 -Package xosdyn
```

The [live test](../tests/makepkg_live.ps1) uses a fresh private RAMFS root
and the guest pacman client. It checks the file list and package integrity,
compares the installed bytes with the archive before and after execution,
then removes the package and its private root. It leaves no persistent
`xosdyn` installation. The malformed ELF tests above are host-only.

To keep the demo available until the end of a session, use a staged
client with no existing `/ram/local.pkg.tar` or `xosdyn` installation.
Transfer the archive once and attach to the shell.

```powershell
pwsh -NoProfile -File scripts/run_elf.ps1 -Port COM4 -File build/pm_xosdyn.elf -Arguments put
pwsh -NoProfile -File scripts/boot.ps1 -Port COM4 -Attach
```

After a successful transfer, inspect the package, install it and try the
interpreter at the board prompt.

```text
pacman -Qp /ram/local.pkg.tar
pacman -U --noconfirm /ram/local.pkg.tar
pacman -Qkk xosdyn
linux /ram/bin/ld-xos /ram/bin/dyn 4
```

When finished, `pacman -R --noconfirm xosdyn` removes the installed
files. The transferred archive is separate from the installation.

## Interpreter limits

* Both files use little-endian i386 `ET_DYN`. Each file and its virtual
  load layout must fit within 64 KiB, with up to 16 program headers.
  Load segments must be ordered and disjoint. The PIE entry point must
  lie in file-backed executable bytes.
* The PIE names exactly one sibling library. The basename may contain
  ASCII letters, digits, dots, hyphens and underscores and cannot start
  with a dot. Its name must match the library's `DT_SONAME`. There is no
  recursive dependency lookup, search path or environment override.
* The interpreter accepts a bounded dynamic table, SysV `DT_HASH` and
  at most 256 symbols per file. It resolves global objects and functions
  eagerly. Symbol versions, weak binding, constructors, TLS and lazy
  binding are outside this profile.
* Each object can have up to 256 combined REL entries. Relative entries
  use symbol zero. Only the PIE may import symbols. Relocation targets
  must be distinct, aligned writable words outside the dynamic table.
  The checks do not enforce hardware memory protection.
* The interpreter removes its own argument, keeps the initial environment
  and adjusts `AT_PHDR`, `AT_PHNUM`, `AT_ENTRY` and `AT_EXECFN` before
  entering the PIE. There is no separate process or runtime linker
  finalizer. The compact CPU's instruction limits still apply.
