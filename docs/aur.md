# Build an AUR source port for XilianOS

The host can inspect [AUR](https://wiki.archlinux.org/title/Arch_User_Repository)
package bases. It cross-builds two reviewed upstream source releases for
the XilianOS i386 ABI. The on-board pacman performs local transactions.

| AUR base | Source release | Guest program |
| --- | --- | --- |
| [hello](https://aur.archlinux.org/packages/hello) | [GNU Hello](https://www.gnu.org/software/hello/) 2.12.3-1 | Print a greeting |
| [xdump](https://aur.archlinux.org/packages/xdump) | [xdump](https://github.com/xfgusta/xdump/tree/v1.0.0) 1.0.0-1 | Read files as hex and ASCII |

## Inspect and build on Windows

Use the [Git and MSYS2 makepkg toolchain](pacman.md#build-vercmp-with-git-and-makepkg)
in a clean checkout with Python 3.10 or newer. Run from the repository root.

```powershell
python -B scripts/xaur.py -Si hello
python -B scripts/xaur.py -Si yay
python -B scripts/xaur.py -S hello
python -B scripts/xaur.py -S xdump
python -B tests/makepkg_i386.py --package hello --check-only
python -B tests/makepkg_i386.py --package xdump --check-only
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

`-S xdump` checks revision `728bf2d56679d862e8b227433e201f04e53c9c60`.
The original recipe lists x86_64. The [local i386 recipe](../ports/makepkg/xdump/PKGBUILD)
compiles the unchanged `xdump.c` from tag v1.0.0. It fetches the same
GitHub release through codeload and verifies SHA-256
`241a4b40a0d94d29f5c68258d16ee0ec2003cb0abb1a0f733bb7060c91e0b7bc`.
The [adapter](../ports/aur/xdump/compat.c) embeds the original MIT notice
in the combined GPL-3.0-only executable. It uses plain text, accepts
nonnegative decimal options and bounds `-w` to 1 through 256. Named
inputs must be regular files. I/O errors give a nonzero status. Always
give a filename for unattended use on UART to avoid waiting for stdin.

For both ports the local PKGBUILD and makepkg configuration must match
the selected XilianOS commit. The builds never source the downloaded
PKGBUILD. Use `--fetch-only` to populate the revision-specific cache under `build/aur`.
If upstream changes, review the new version before changing the pins.
A previously populated cache can be checked and reused without network access.

```powershell
python -B scripts/xaur.py -S hello --offline
python -B scripts/xaur.py -S xdump --offline
python -B tests/xaur.py -v
wsl -d Ubuntu --exec python3 -B tests/hello_wsl.py -v
wsl -d Ubuntu --exec python3 -B tests/xdump_wsl.py build/makepkg_xdump.elf -v
```

The WSL tests run the same i386 ELFs under Linux. They check option
handling, failed writes and the full byte range for xdump.
For an instruction-level check use the [compact RTL replay](uart_elf.md#compact-rtl-replay)
with `--hello --xdump`.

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
root in RAMFS, checks the installed bytes and runs the programs. It
removes the test package and directory and restores the original view.

```powershell
pwsh -NoProfile -File scripts/stage_pacman.ps1 -BuildOnly
pwsh -NoProfile -File tests/makepkg_live.ps1 -Port COM4 -Package hello
pwsh -NoProfile -File tests/makepkg_live.ps1 -Port COM4 -Package xdump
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

For xdump, transfer `build/pm_xdump.elf` instead, install from the same
empty inbox and run `pacman -Qkk xdump` followed by
`linux /ram/bin/xdump -w 4 /ram/pm.conf`. The ten bytes of the sample
configuration give the following output.

```text
00000000  5b 6f  70 74  |[opt|
00000004  69 6f  6e 73  |ions|
00000008  5d 0a         |].|
0000000a
```

Use `pacman -R --noconfirm xdump` to remove it. For an offline test with
Unicorn, keep `build/makepkg_xdump.elf` and run these commands. The test
disk contains a file fragmented across FAT32 clusters 3 and 9. The
fixture redraws the same 160x120 background on demand to free space for
its additional ELF files. Normal kernels keep their wallpaper cache.

```powershell
pwsh -NoProfile -File tests/board.ps1 -BuildOnly -Idt
python -B tests/boot_i386.py --fixture
python -B tests/xdump_fat.py
```

The Hello build also produces `build/makepkg_hello.elf` and the normalized
`build/hello-2.12.3-1-i386.pkg.tar`. The ELF and the packaged copy must
match byte for byte. Ordinary packages support up to eight files and
96 KiB of combined payload. The board has no native Git, Bash, makepkg,
network package client or yay. Do not execute arbitrary binaries in this
single-address-space environment.
