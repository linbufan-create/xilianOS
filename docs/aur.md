# Build an AUR source port for XilianOS

The host can inspect [AUR](https://wiki.archlinux.org/title/Arch_User_Repository)
package bases. The build command currently accepts one reviewed port,
[hello](https://aur.archlinux.org/packages/hello) 2.12.3-1. It compiles
the actual [GNU Hello](https://www.gnu.org/software/hello/) source for
the XilianOS i386 ABI. The on-board pacman performs local transactions.

## Inspect and build on Windows

Use the [Git and MSYS2 makepkg toolchain](pacman.md#build-vercmp-with-git-and-makepkg)
in a clean checkout with Python 3.10 or newer. Run from the repository root.

```powershell
python -B scripts/xaur.py -Si hello
python -B scripts/xaur.py -Si yay
python -B scripts/xaur.py -S hello
python -B tests/makepkg_i386.py --package hello --check-only
```

`-Si BASE` reads the current AUR Git revision without checking out a
working tree. It prints a JSON summary of .SRCINFO, combining fields for
split packages. It does not resolve dependencies. A listed i686 architecture
alone says nothing about compatibility with the compact processor.

`-S hello` builds locally. It does not access a serial port. The
[adapter](../scripts/xaur.py) checks both .SRCINFO and PKGBUILD at
`5ebfec0b8e0923aa40f058d64bb7d2c49f428221`. The AUR shell recipe is
never executed. The adapter pins the [release tarball](https://ftp.gnu.org/gnu/hello/hello-2.12.3.tar.gz)
with SHA-256 `0d5f60154382fee10b114a1c34e785d8b1f492073ae2d3a6f7b147687b366aa0`.
It reads only `src/hello.c` and `COPYING` from the verified archive.
Use `--fetch-only` to populate the revision-specific cache under `build/aur`.
If upstream changes, review the new version before changing the pins.
A previously populated cache can be checked and reused without network access.

```powershell
python -B scripts/xaur.py -S hello --offline
python -B tests/xaur.py -v
wsl -d Ubuntu --exec python3 -B tests/hello_wsl.py -v
```

The WSL test runs the same i386 ELF with a Linux kernel. It checks option
order, long input, help, version, invalid arguments and failed writes.
For an instruction-level check use the [compact RTL replay](uart_elf.md#compact-rtl-replay)
with `--hello`.

The [local recipe](../ports/makepkg/hello/PKGBUILD) uses the original C file,
the project's int 0x80 runtime and a [small compatibility layer](../ports/aur/hello/compat.c)
for GNU interfaces. The port uses the C locale and full option names.
There are no translation catalogs or general gnulib implementation.
The GNU source remains GPL-3.0-or-later. The combined port uses GPL-3.0-only
project code. Keep the complete corresponding sources and license if
redistributing. Do not publish the raw host archive with its build metadata.

## Try it on a running board

Use an idle shell with the [resident client](pacman.md) already staged.
The test sends the new client separately over UART, uses a unique test
root in RAMFS, checks the installed bytes and runs four commands. It
removes the test package and directory and restores the original view.

```powershell
pwsh -NoProfile -File scripts/stage_pacman.ps1 -BuildOnly
pwsh -NoProfile -File tests/makepkg_live.ps1 -Port COM4 -Package hello
```

To keep the program in RAMFS for the current session, use the transfer
command below with an empty inbox. Close any serial terminal first.

```powershell
pwsh -NoProfile -File scripts/run_elf.ps1 -Port COM4 -File build/pm_hello.elf -Arguments put
pwsh -NoProfile -File scripts/boot.ps1 -Port COM4 -Attach
```

Continue only after `Saved /ram/local.pkg.tar` and `Exit 0`. An existing
inbox file causes refusal. Review it separately before proceeding.

```text
pacman -Qpil /ram/local.pkg.tar
pacman -U --noconfirm /ram/local.pkg.tar
pacman -Qkk hello
linux /ram/bin/hello -g XilianOS
linux /ram/bin/hello --traditional
```

Expect `XilianOS` and `hello, world`. To undo this installation use
`pacman -R --noconfirm hello` and remove your own transfer file with
`rm /ram/local.pkg.tar`. For PC testing, follow the [GRUB guide](grub_pc.md).

The build also produces `build/makepkg_hello.elf` and the normalized
`build/hello-2.12.3-1-i386.pkg.tar`. The ELF and the packaged copy must
match byte for byte. Ordinary packages support up to eight files and
96 KiB of combined payload. The board has no native Git, Bash, makepkg,
network package client or yay. Do not execute arbitrary binaries in this
single-address-space environment.
