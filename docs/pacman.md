# Porting pacman to XilianOS

The current target is the version comparison utility from Arch's
[pacman 3.5.4 source distribution](https://sources.archlinux.org/other/pacman/pacman-3.5.4.tar.gz).
The two upstream C files compile unchanged. The build links the CLI in
`src/util/vercmp.c` with `alpm_pkg_vercmp` from `lib/libalpm/version.c`.
This older release is a bounded target for offline interoperability tests.
No support for current Arch repositories or package formats is implied.

## Build and compare

Use the normal Clang and LLD toolchain, Python 3 and PowerShell 7.2 or
newer. The optional `-Test` switch runs Arch's `test/util/vercmptest.sh`
under WSL Ubuntu with i386 execution enabled. Omit it for compilation only.

```powershell
pwsh -NoProfile -File scripts/build_vercmp.ps1 -Test
python -B tests/prepare_pacman.py -v
```

The [preparation script](../scripts/prepare_pacman.py) accepts only a
1,676,599-byte source archive with this pinned SHA-256 digest.

```text
8dae177eaca66a521bbc2582a6919c9682e161b457871d03a340410d50fb7e45
```

For an offline build, pass `-Archive PATH` to the build script, or reuse
`build/pacman-3.5.4.tar.gz`. On every build the preparation step verifies
the archive and compares the extracted tree with a clean copy. Changes in
`build/pacman-3.5.4/` stop the build. Keep port code in
[ports/pacman](../ports/pacman/) to preserve the upstream tree. The upstream
sources carry GPL-2.0-or-later notices. The local code is GPL-3.0-only.
The archive, extracted sources and linked binary stay under ignored `build/`.

The [i386 entry](../ports/pacman/entry.s) passes argc and argv from the
Linux initial stack to main. The build uses the project libc with INT 80h
for output, heap growth and exit. The port adds C-locale character tests,
`strdup` and `strrchr`. Archive types are opaque declarations required by
upstream headers. No archive library or decompressor is linked.

## Run on the board

Use an idle Tang Nano 20K running the full [ELF1 kernel](uart_elf.md).
Close any serial viewer first. Each invocation transfers the standalone ELF
into SDRAM and checks the guest response over USB. The example compares
package releases and should print `-1` with exit status 0.

```powershell
pwsh -NoProfile -File scripts/run_elf.ps1 -Port COM4 -File build/vercmp.elf -Arguments '1.5-1 1.5-2'
pwsh -NoProfile -File tests/vercmp_live.ps1 -Port COM4
```

The live test rebuilds the guest, checks its hash before every upload,
and reads the 42 input pairs and expected results from the pinned upstream
test script. It repeats each comparison with the arguments reversed.
The idle shell or HD Files home view is restored on completion.

## Remaining work

`vercmp` exercises one part of libalpm. The full `pacman` frontend and
its local database backend are separate targets. The next observable
milestone is a real `pacman -Q` query against a controlled local database,
including a changed fixture and a missing-package case. It requires the
frontend's argument and configuration handling, libalpm initialization
and directory traversal in `lib/libalpm/be_local.c`. Installation and
removal require separate transaction and archive tests. No Arch package
is installed by these commands. The [XPM catalog](packages.md) remains
independent.
