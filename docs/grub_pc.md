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

Use the usual [Windows build tools](../README.en.md) and the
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
