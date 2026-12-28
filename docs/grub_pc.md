# Boot XilianOS with GNU GRUB

The i386 PC target uses a BIOS CD, GNU GRUB and the
[Multiboot v1 protocol](https://www.gnu.org/software/grub/manual/multiboot/).
It runs the shared XilianOS shell, RAMFS, application loader and system
calls in the guest. The interactive console is COM1 at 115200 8N1.
Use 32 MiB of guest RAM. No host disk or network is required.

This target has no PC graphics driver, persistent disk, SD controller,
UEFI loader or multitasking. The desktop and the existing SD, SPI and
UART boot paths belong to the Tang Nano 20K target. Never write this
ISO or the PC ELF into an FPGA boot slot.

## Build the bootable CD

Use the usual [Windows build tools](../README.en.md), host Python 3 and
GCC for PIE preflight, and the
Xilian-32 SDK in `C:\Tools\x86_cpu_from_scratch\fpga\tn20_c`.
The [PC builder](../scripts/build_pc.ps1) accepts `-Hardware PATH`
for another checkout. Under WSL Ubuntu use Python 3, `grub-common`,
`grub-pc-bin`, `xorriso` and `qemu-system-x86`. A missing tool can be
installed using Ubuntu's packages. This only needs the GRUB utilities
and BIOS modules. Do not install GRUB onto a drive.

In PowerShell at the repository root run the following commands.

```powershell
pwsh -NoProfile -File scripts/build_pc.ps1
wsl -d Ubuntu --exec python3 -B scripts/grub_iso.py
wsl -d Ubuntu --exec python3 -B tests/grub_pc.py
```

The build places `XilianOS.elf` and `XilianOS.iso` under `build/pc/`.
[grub_iso.py](../scripts/grub_iso.py) checks the kernel with
`grub-file --is-x86-multiboot` and the [menu](../boot/pc/grub.cfg)
with `grub-script-check` before running `grub-mkrescue`. Only the
kernel and GRUB configuration are staged as project files. GRUB
generates the other CD contents. Keep distribution licenses and source
obligations in mind if redistributing this image. It is excluded from Git.

## Use the console

Start [QEMU](https://www.qemu.org/docs/master/system/invocation.html)
with a read-only CD drive. GRUB selects XilianOS after two seconds.

```powershell
wsl -d Ubuntu --exec qemu-system-i386 -machine pc,accel=tcg -m 32M -boot order=d -cdrom build/pc/XilianOS.iso -display none -serial mon:stdio -nic none -no-reboot
```

Wait for `XilianOS Multiboot v1 OK` and `xos>`. Try these commands.

```text
info
mounts
write /ram/hello Hello from GRUB
cat /ram/hello
run :idt
run :int80
linux :abi
linux :files /ram
linux :memory /ram
halt
```

`linux :abi` deliberately returns 37 and `run :int80` returns 42.
`halt` stops the guest CPU. Press Ctrl+A followed by X to leave the
QEMU terminal multiplexer. RAMFS is lost when the VM exits.

## Exercise real package operations

Build the [pacman client](pacman.md) and [xostext](pacman.md#build-cat-and-head)
in the same checkout. The recipe exports its committed inputs with Git.

```powershell
pwsh -NoProfile -File scripts/stage_pacman.ps1 -BuildOnly
python -B scripts/makepkg_xos.py xostext
wsl -d Ubuntu --exec python3 -B tests/grub_pc.py --packages
```

The [integration test](../tests/grub_pc.py) boots the ISO through BIOS,
waits for the GRUB menu and kernel banner on COM1 and checks actual shell
responses. It exercises editing, RAMFS, application input, the IDT,
Linux i386 initial stack, file calls and memory management. With
`--packages` it also transfers two ELF files through the emulated serial
port, pauses between packets, stages pacman, installs both programs,
checks their records, runs them from RAMFS and removes the package.
There is no `-kernel` shortcut or connection to a physical serial port.

Add `--aur` after [building the three ports with --repo](aur.md#install-by-name).
It includes the package tests, installs GNU Hello and xdump individually,
then installs all three by name and exercises urlencode in both directions.
Add `--execve` after building the [replacement probes](execve.md) and
`--grepcidr` after building [the fourth port](aur.md). Together they
also replace a running program with pacman and the installed filter.
The latter flag includes the package tests, so build xostext as well.
Use [PIPE.ELF and PIPELINE.ELF](pipes.md) with `--pipe --ddate` and
the xostext, ddate and minised carriers to check two-program pipes after
a CD boot. A standalone `--pipe` tests the pipe system calls alone.
Add `--coop` with COOP.ELF, PIPELINE.ELF, xostext and minised to test
cooperative switching, TLS selectors, live waits and streaming beyond
4096 bytes. Add `--hexd` for the plain hex display check.
With [POLL.ELF](poll.md) and [makepkg_csvquote.elf](aur.md), add
`--poll --csvquote` to check descriptor readiness, error paths, i386
timeout layouts and the exact escaped CSV bytes through the guest UART.
Use `--remap --fex` with [REMAP.ELF](filemap.md#resize-an-anonymous-mapping)
and [makepkg_fex.elf](aur.md) for anonymous page relocation and field
selection. Add `--aur --pipe` with the corresponding package and pipe
fixtures to pass the output of pacman to the installed fex program.
Use `--filemap --qprint` with [FILEMAP.ELF](filemap.md) and
[makepkg_qprint.elf](aur.md) to test private mappings and MIME conversion.
With `--packages --aur` and pm_qprint.elf this also maps the installed
ELF, executes it through the regular loader and checks the package.

Use `--bgrep` for the [bgrep port](aur.md) and `--dyn` for the
[experimental i386 interpreter](dynamic.md). Either option also runs
the pacman and xostext checks above. After building those fixtures and
the ISO, the two checks can share a single CD boot.

```powershell
python -B scripts/xaur.py -S bgrep
python -B scripts/package_dyn.py
wsl -d Ubuntu --exec python3 -B tests/grub_pc.py --bgrep --dyn
```

The guest installs `xosdyn` from `pm_xosdyn.elf`, runs the trusted PIE
through `ld-xos`, checks two sums and a rejected argument, then verifies
and removes the package. The bgrep check uses `pm_bgrep.elf` to install
the binary search tool. It checks the two wildcard matches in `XOS-XOS`
at offsets 0 and 4 and a no-match exit status of 1 before checking and
removing bgrep.

With [FORK.ELF and SPAWN.ELF](fork.md), add `--fork` to check the child
and restored parent. Use `--ddate` with the xostext and ddate carriers to
test installation of the calendar port. Together these options launch
pacman and ddate through fork, execve and waitpid, including a rejected
date with status 255.
Add `--relative` after building [REL.ELF](uart_elf.md#static-pie) to test
the self-relocating probe twice. The default PC test
also exercises the [static PIE](uart_elf.md#static-pie) probe and runs
the [device probe](../tests/linux_devices.c). It runs
the [i386 TLS probe](../tests/linux_tls.c) twice to check that guest state
is discarded. Keep the companion ELFs from the same build as the ISO.

## Static musl

This optional test uses Zig's unmodified musl startup and libc with an
ordinary C `main`. Build the ISO as above, then run the same executable
under WSL and XilianOS. The host build uses Zig with the x86-linux-musl
target and links at 0x100000. The test requires an i386-capable WSL kernel.

```powershell
pwsh -NoProfile -File scripts/build_musl.ps1
wsl -d Ubuntu --exec ./build/pc/MUSL.ELF check
wsl -d Ubuntu --exec python3 -B tests/grub_pc.py --musl
```

The [program](../tests/linux_musl.c) checks initialized and zero-filled
thread-local variables, TID, errno, malloc, a write to `/dev/null` and
buffered output. Expect `i386 musl OK` once on Linux and twice on COM1.
The second upload verifies a fresh TLS block. The kernel exports one TID
and accepts `set_tid_address`. There is no shared task to wake on exit.

The [PC implementation](../boot/pc/tls.c) uses GDT slots 6 through 8 for
`set_thread_area` and `get_thread_area`. The kernel validates one static
PT_TLS template in an i386 Linux ET_EXEC. Its size is at most 64 KiB,
its alignment is a power of two up to 4096, and its initialized bytes
must match a file-backed PT_LOAD. Musl finds the template via AT_PHDR
and sets up its own thread pointer. This static TLS path does not provide
pthreads, process isolation or dynamic musl loading. The separate
[ld-xos experiment](dynamic.md) supports one freestanding library and
does not implement TLS.
The optional [compact GS profile](uart_elf.md#compact-static-tls) implements
one slot and a smaller instruction set. Keep the PC-specific probes on PC.
Use `--gs-tls` with the QEMU test to run the separate `GS.ELF` and
`MUSLMIN.ELF` twice each after following the compact build instructions.

## Memory and entry point

The [linker script](../boot/pc/pc.ld) keeps the Multiboot header at
the start of the first loadable segment. The kernel starts at 8 MiB,
above the existing application arena and stack. GRUB supplies the
Multiboot magic and memory information. The [entry code](../boot/pc/start.asm)
installs a flat GDT and a private stack. The [platform code](../boot/pc/platform.c)
checks memory for the low staging area and high kernel before entering
the common shell. The PC RAMFS pool lives in the kernel BSS above 8 MiB
to avoid the conventional PC video and firmware region. The shell starts
in `/ram`. PC programs get `HOME=/ram` and `PATH=/ram/bin:/ram`.
Applications run in the same privilege domain as the kernel. Only run
trusted code.
