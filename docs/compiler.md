# Compile C for the compact XilianOS CPU

The [xos-cc driver](../scripts/xos_cc.py) uses the installed
[Clang cross-compiler](https://clang.llvm.org/docs/CrossCompilation.html) and
LLD to produce a static Linux i386 executable from one or more local C
files. It leaves the original sources and the system compiler unchanged.
Start in the XilianOS repository with Python 3.10+, Clang, GNU objdump
and GCC on PATH. The Windows build can also use the LLD bundled with Rust.

```powershell
python -B scripts/xos_cc.py -o build/CC.ELF tests/cc/main.c tests/cc/stats.c
```

[main.c](../tests/cc/main.c) passes a structure by value to
[stats.c](../tests/cc/stats.c). The program counts ASCII vowels and prints
the input length. It uses standard C headers and a normal `main` function.
On an idle, full XilianOS kernel, send the trusted executable over UART.

```powershell
pwsh -NoProfile -File scripts/run_elf.ps1 -Port COM4 -File build/CC.ELF -Arguments XilianOS
```

The expected reply is `XilianOS: 8 bytes, 4 vowels` followed by `Exit 0`.
Omitting the argument prints `usage: words TEXT` and returns 2. Change
`COM4` for your board. Running the example needs no Flash or SD update.

## What the driver adapts

* Target settings select 32-bit i386, soft float, no SSE or MMX and a
  static executable linked at `0x100000`. The entry code consumes the
  Linux argument stack. Files and output use the i386 system call ABI.
* The driver links the [small C runtime](../libc/) and the filesystem,
  string and option helpers used by the [pacman port](pacman.md).
  Supply additional project headers with `-I` and definitions with `-D`.
  Those settings apply to your files only. Use `-Werror` for strict builds.
* A compiler pass between Clang and the assembler replaces supported
  AT&T forms with baseline instruction sequences. Register `BT`, `BTS`,
  `BTR` and `BTC` use the low five index bits, preserve ZF and return
  the old bit in CF. Register `BSWAP` uses flag-neutral moves. Register
  `SHLD` and `SHRD` accept immediate and CL counts, including aliases
  and masked zero counts. These expansions use up to twelve temporary
  stack bytes. Immediate-index `BT` on a simple memory source snapshots
  the word before borrowing EAX, preserves ZF and returns the tested bit
  in CF. It never stores through the original address. Modifying memory
  bit operations, variable-index memory tests and inline assembly are
  outside this pass. Bit scans (`BSF` / `BSR`) snapshot their register or
  simple memory operand before writing the result and set ZF on zero.
  They use eight bytes of stack. Forward `REP MOVS` and `REP STOS` loops
  preserve flags and honor a zero count. They
  assume the forward direction required by the C ABI. Inline assembly
  remains the author's responsibility.
* The build log counts replacements. On Clang 22.1.8 the example above
  needs one `REP MOVSB` and one register `BT` replacement.
  A zero count is normal for code
  that already uses baseline instructions. The driver checks the linked
  disassembly for known unsupported instructions and runs the kernel ELF
  layout checker before publishing the output. Execution still needs
  testing on the intended CPU.

The [bgrep recipe](../scripts/build_bgrep.ps1) uses the same driver with
`--freestanding` and `--retain bgrep_license`. Source verification, the
upstream-specific C adapter and the package metadata still belong to the
[reviewed port](aur.md). An unknown AUR recipe is never executed by this
driver. Missing headers and symbols produce compile or link errors.
Packages needing threads, a full libc, a network stack or a shell must
still be ported. See [ld-xos](dynamic.md) for the separate shared-library
experiment.

## Check the result

Use the existing Python environment with Unicorn and an isolated
`build/XilianOS.bin` for the guest tests. The [compact RTL test](uart_elf.md)
also needs the usual PIE and device fixtures. For the PC test build the
[GRUB ISO](grub_pc.md) and PC fixtures first.

```powershell
python -B tests/cc_driver.py --guest
python -B tests/cc_lower.py
python -B tests/cc_i386.py
wsl -d Ubuntu --exec python3 -B tests/cc_i386.py --linux
python -B tests/compact_uart.py --cc
wsl -d Ubuntu --exec python3 -B tests/grub_pc.py --cc
```

The driver test checks missing headers, missing symbols, an unsupported
instruction and preservation of the previous output after rejection.
The lowering test compares the original instructions and their replacements
in Unicorn. The guest and WSL tests compare the same program's output and
exit status. Only the UART command above exercises a physical board.
