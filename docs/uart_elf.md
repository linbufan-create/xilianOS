# Running a Linux i386 ELF over USB serial

The full kernel can load a trusted static ELF from the idle shell with no
filesystem writes or kernel restart. Close the serial terminal first. The
compressed `-ShellOnly` kernel, older installations, and the FPGA boot ROM do
not implement ELF1. Only the transport is file-free. Guest code has the same
privileges as the kernel, including access to memory, devices and files.
Use only binaries you trust. The script expects a terminating guest with
text output and no stdin prompts.

## Offline layout check

Build the two probes or substitute your own files. Python 3 and host GCC
are sufficient to check existing files. No board or open serial port is needed.

```powershell
pwsh -NoProfile -File scripts/build_app.ps1 -LinuxAbi
pwsh -NoProfile -File scripts/build_app.ps1 -LinuxAbi -Source tests/linux_large.s -Output build/LARGE.ELF
python -B scripts/check_elf.py build/ABI.ELF build/LARGE.ELF
```

The [checker](../scripts/check_elf.py) compiles a temporary
[helper](../scripts/check_elf.c) under `build/` once per invocation. Each file
is opened read-only and staged in host memory using the kernel's
`elf32_stage`. It applies the sender's OSABI restriction (System V or Linux),
calls `elf32_prepare` with mapped program headers required, and constructs
the Linux initial stack with only `:uart` in `argv`. The helper never jumps
to the entry point.

Compare `end` (exclusive, including BSS) with `ceiling` (the first unavailable
address). For a large image, even extra bytes outside loadable segments
lower the staging address and can cause a rejection. Each file gets an
`OK` line with entry, program table and stack information or a `REJECT` line
with a reason. The command checks all inputs and exits with 0 for all
accepted, 1 for any rejection, or 2 for a usage or setup error.
**Layout only.** This check cannot establish instruction or syscall
compatibility, guest safety, or successful execution on a particular board.

## Run trusted probes on the board

Use the port connected to the idle shell. These commands transfer and
execute the binaries.

```powershell
pwsh -NoProfile -File scripts/run_elf.ps1 -Port COM4 -File build/ABI.ELF -Arguments 'alpha "two words"'
pwsh -NoProfile -File scripts/run_elf.ps1 -Port COM4 -File build/LARGE.ELF
```

The first probe checks registers, startup stack, environment, auxiliary vector
and errno. It returns 37 for the example or 11 for `wrong`. The second uses
`write` on data placed beyond byte 131072 and prints `i386 high segment OK`
before returning 0. A completed transfer can still produce a nonzero guest
exit code. The script reports that status separately from transport errors.
`argv[0]` is `:uart`. Use at most seven more words and 63 printable ASCII
characters including `linux :uart `. The kernel must support INT 80h.

## Static PIE

The Linux entry accepts a limited form of static ET_DYN on both targets.
The loader places a zero-origin program at a fixed bias of 0x100000 and
adjusts the initial entry, AT_ENTRY, AT_PHDR and heap boundary. The first
load segment must include the complete program table. Alignment and
staging bounds are checked before installing any segment. The native
`run` ABI remains ET_EXEC only.

```powershell
pwsh -NoProfile -File scripts/build_app.ps1 -LinuxAbi -Pie -Source tests/linux_pie.s -Output build/PIE.ELF
python -B scripts/check_elf.py build/PIE.ELF
python -B tests/linux_pie.py build/XilianOS.bin build/PIE.ELF
```

The last command needs Unicorn and a newly built full kernel. Older
kernels may have the same banner and still reject PIE. The [probe](../tests/linux_pie.s)
derives addresses from EIP, checks auxv and changes its data and BSS.
Running it twice tests reinitialization. It also runs unchanged on Linux.

Both the builder and sender run the shared loader preflight for PIE.
LLD may emit PT_DYNAMIC even without an interpreter. The loader permits
one mapped table of at most 16 entries with DF_1_PIE, inert metadata and
a zero terminator. The default preflight and the C2 `-FitProm` loader
require a relocation-free image. A C pointer initializer can introduce
a relocation even with `-fPIE`.

Full Tang and PC kernels can also validate an executable's relative
relocations before copying any segment. The program must apply the load
bias itself. For a guest with its own `_start`, use the
[entry stub](../apps/pie_start.s) and opt in explicitly.

```powershell
pwsh -NoProfile -File scripts/build_app.ps1 -LinuxAbi -Pie -SelfReloc -Source tests/linux_relative.c -Output build/REL.ELF
python -B scripts/check_elf.py --self-reloc build/REL.ELF
python -B tests/linux_pie.py --relative
```

The last test also needs `PIE.ELF` from above and a current full
`build/XilianOS.bin`. It rejects a damaged entry size and runs the
[real pointer probe](../tests/linux_relative.c) twice. The code checks
one data pointer and two function pointers before changing them.
The stub locates its zero-origin image using AT_PHDR and expects the
program headers immediately after the 52-byte ELF header. Its fourth
relative fixup is a sentinel to detect a second application of the bias.

The loader accepts DT_REL, DT_RELSZ, DT_RELENT of 8 and an optional
matching DT_RELCOUNT. The table must be backed by a read-only segment.
Only 1 to 1024 symbol-zero `R_386_RELATIVE` entries are supported.
Destinations must be increasing, aligned, writable, non-executable
words outside the header segment and dynamic table. The kernel's static
PIE path rejects shared library imports, PLT relocations, RELA, RELR,
PT_INTERP and PIE with PT_TLS. The host checker cannot prove that a
program contains working startup code. Use
`-SelfReloc` with `scripts/run_elf.ps1` only on a compatible kernel and
with reviewed binaries. Older kernels may share the same banner.

## Layout and protocol

The same [loader](../kernel/elf32.c) validates filesystem and UART images.
Use little-endian ELF32 ET_EXEC or the static PIE subset above, at most
16 program headers, the complete program table in a PT_LOAD, and an entry backed by executable file bytes.
Use the compact instruction subset. The kernel does not follow PT_INTERP
automatically or support high Linux link addresses or memory isolation.

For the trusted [ld-xos experiment](dynamic.md), send the static package
carrier and install its contents in RAMFS. Start `ld-xos` explicitly
with the PIE path as its first argument. Keep the shared library beside
the PIE. Sending the PIE itself to `linux :uart` still fails.

The default FPGA build rejects PT_TLS. See [compact static TLS](#compact-static-tls)
for the optional Linux ET_EXEC profile.

- Up to 128 KiB uses the original low staging area at 0x40000. RAMFS still
  starts at 0x60000 and ends at 0x100000.
- Larger files through 3 MiB use `(0x780000 - file_size) & ~15`. The loadable
  segments, **including BSS**, must fit between 0x100000 and that address.
  The temporary copy becomes reusable after installation. The limit is on
  file size and does not guarantee every layout will fit.
- The [host](../scripts/run_elf.ps1) checks the shell banner and sends
  `linux :uart` with optional arguments at 562500 baud, 8N1. Only after
  `XOS ELF1` does it write two eight-digit uppercase hexadecimal fields for
  file size and IEEE CRC32. The [receiver](../kernel/elf_uart.c) requests
  each block with `NEXT`. Send up to 512 file bytes encoded as uppercase hex
  per block, with no separators or terminators. Replies end in CRLF.
- `ELF OK` confirms the checksum. The loader then validates all segments
  before installing any of them. Invalid hex, size errors, UART faults,
  receive timeouts and checksum failures abort the transfer. Reconnect to
  an idle shell before retrying. CRC checks transmission errors only.

## Compact RTL replay

This optional check needs the full kernel, Clang/LLD, the Xilian-32 checkout
and MSYS2 UCRT64 with Verilator, GNU make and G++. From the XilianOS root
build the two probes, then run the [driver](../tests/compact_uart.py).

```powershell
pwsh -NoProfile -File scripts/build_app.ps1 -LinuxAbi -Pie -Output build/PIE.ELF
pwsh -NoProfile -File scripts/build_app.ps1 -LinuxAbi -Source tests/linux_devices.c -Output build/DEVICES.ELF
python -B tests/compact_uart.py
```

Use `--hardware PATH` or `--msys PATH` for a different checkout or toolchain.
Add `--hello --urlencode --xdump --repo` after [building the AUR bundle](aur.md)
to test the three programs plus repository creation and removal.
Add `--grepcidr --ddate` for the address filter and calendar converter. Use `--execve` with the
[replacement probes](execve.md) on a full kernel. Run `--exec-packages`
separately from `--repo` to test execve into pacman and its installed
filter within the simulator's cycle budget. See the [fork replay](fork.md)
for the standalone `--fork` and `--fork-packages` checks. The
[pipe replay](pipes.md) uses `--pipe --minised` to exercise the FIFO and
the editor, then `--pipe-packages` separately for pacman output filtering.
Use `--remap --fex` with [REMAP.ELF](filemap.md#resize-an-anonymous-mapping)
and [makepkg_fex.elf](aur.md) to check allocation, relocation and field
selection. Run `--fex-packages` separately with PIPELINE.ELF and the
pacman and fex carriers for the installed `pacman -Q fex | fex 2` test.
Use `--filemap --qprint` with [FILEMAP.ELF](filemap.md) and
makepkg_qprint.elf for private mappings and quoted-printable conversions.
Run `--filemap-packages` separately to install, map, execute, check and
remove the qprint package in compact RTL simulation.

Use `--bgrep` with [makepkg_bgrep.elf](aur.md) to check exact and wildcard
byte matches and a no-match exit status. Add `--dyn-packages` for the
[explicit i386 interpreter](dynamic.md). With the full kernel and the
two probes above, run both checks together.

```powershell
pwsh -NoProfile -File scripts/stage_pacman.ps1 -BuildOnly
python -B scripts/xaur.py -S bgrep
python -B scripts/package_dyn.py
python -B tests/compact_uart.py --bgrep --dyn-packages
```

This replay uploads bgrep directly. It uses `pacman_bootstrap.elf` and
`pm_xosdyn.elf` to install, run, verify and remove `xosdyn` in the
simulated guest. Run `--dyn-packages` separately from `--repo` and
other package modes. Both checks require a full kernel without `--embedded`.

Use `--poll --csvquote` with POLL.ELF and makepkg_csvquote.elf to
test descriptor readiness and CSV escaping. Use `--reg-bitops` with
POLL_BITS.ELF to exercise compiler-generated BTS on enhanced compact RTL.
See [poll and select](poll.md) for build commands and kernel requirements.
Use `--coop --hexd` with COOP.ELF and makepkg_hexd.elf for two-way pipe
traffic and a plain hex dump. Adding `--gs-tls` with the GS and musl
fixtures also checks restoration of two distinct live GS bases.
Run `--stream-packages` separately to install both packages and read
line 600 from a file larger than the pipe. See the [two phases](pipes.md#reproduce-the-checks)
for the inputs and cycle limits.
Use `--relative` with `REL.ELF` to exercise the guest startup path twice.
The [harness](../tests/compact_uart.cpp) runs the actual compact core, decoder,
register file, ALU and iterative multiplier/divider. It starts with the kernel
at 0x2000 and a reset line that sets ESP and performs the XL33 far jump.
An 8 MiB byte array responds with deterministic stalls. The driver feeds
the normal ELF1 packets at the I/O ports and checks the exact output,
including IDT delivery, program results, exit status and return to ROM.

The harness substitutes RAM, UART registers and a minimal reset stub.
It does not simulate the SDRAM controller, UART pins, complete boot ROM,
video or SD card. It opens no physical serial port.

## Embedded shell replay

Build with `scripts/build_flash.ps1` and the matching Xilian-32 SDK.
The C2 image uses a 50 KiB pROM budget including the decompressor.
Only this profile opts into section garbage collection and strips
embedded program symbols, keeping the ABI reference ELF intact. Run
`pwsh -NoProfile -File tests/embedded.ps1` to check the block format,
then `python -B tests/compact_uart.py --embedded`. This starts the
actual `embedded.bin` at 0x2000, checks both boot messages and runs
the IDT, ABI, file and memory probes after the kernel handoff.
The shell-only profile has no UART ELF upload command.

## Compact static TLS

The matching Xilian-32 loader must be built with `-GsTls`. The kernel
reads byte port 0xB0 and requires 0x67 before accepting one static PT_TLS
in Linux ET_EXEC. The legacy profile returns -ENOSYS for syscall 243
and 244. Native `run` and PIE never opt in. Use only reviewed guests.
The layout checker cannot prove that a program uses supported instructions.

The [compact implementation](../kernel/compact_tls.c) supports one
`set_thread_area` / `get_thread_area` slot (entry 6, selector 0x33).
It accepts a flat writable descriptor with flags 0x51, limit 0xfffff
and a base below 8 MiB. The kernel clears the slot on guest exit.
Guest code and kernel still share privileges and memory. There is no
thread scheduler, dynamic linker or general GDT.

Build the full kernel, PIE and device probes as above. The second
program uses Zig's stock i386 musl startup, initialized and zero-filled
thread-local variables, `write` and `_Exit`.

```powershell
pwsh -NoProfile -File scripts/build_app.ps1 -LinuxAbi -Source tests/linux_gs.c -Output build/GS.ELF
pwsh -NoProfile -File scripts/build_musl_min.ps1
python -B scripts/check_elf.py --gs-tls build/MUSLMIN.ELF
wsl -d Ubuntu --exec ./build/GS.ELF
wsl -d Ubuntu --exec ./build/MUSLMIN.ELF
python -B tests/compact_uart.py --legacy-tls
python -B tests/compact_uart.py --gs-tls
```

The first RTL replay checks that the legacy CPU rejects the same static
TLS executable. The second runs both programs twice. Expect `i386 GS OK`
and `i386 musl TLS OK`, each followed by `Exit 0`. These runs use Verilator.
To compare with a real GRUB boot under QEMU, see the [PC guide](grub_pc.md#static-musl).
Only on matching hardware and kernel does `scripts/run_elf.ps1 -GsTls`
make sense. It opts into the host layout check without changing the FPGA.
The larger PC musl example uses additional instructions.

During guest execution `readv` and `writev` reuse 8 KiB of idle low ELF
staging for the iovec snapshot. The single guest cannot pass that range
as a system call buffer. The snapshot prevents an earlier read from
changing a later vector. Build and run the 1024-entry limit and alias tests
with the full kernel and Unicorn.

```powershell
pwsh -NoProfile -File scripts/build_app.ps1 -LinuxAbi -Source tests/linux_iov.c -Output build/IOV.ELF
python -B tests/linux_iov.py
```

## Reproduction

Build the full kernel and both probes above. For offline checks use GCC
and the existing Unicorn environment. For the live comparison use WSL
Ubuntu with i386 support and an idle board already running that kernel.

```powershell
python -B tests/check_elf.py
pwsh -NoProfile -File tests/elf32.ps1
python -B tests/uart_elf.py
pwsh -NoProfile -File tests/linux_live.ps1 -Port COM4 -KernelPath build/XilianOS.bin -Uart
```

The host tests cover the 3 MiB boundary, the first byte beyond it, BSS
overlap and out-of-range staging. The emulator injects malformed packets,
checks for unexpected interrupts on rejection, and verifies a RAMFS file
survives the transfers. The live test rebuilds the trusted ABI probe,
checks for one byte-identical copy inside the supplied local kernel and
compares Linux and board output. It cannot read back the running kernel.
Omit `-Uart` for earlier kernels that only support the embedded ABI probe.
The test restores the initial idle shell or HD Files home view.
