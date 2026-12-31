# Build an AUR source port for XilianOS

For guest-side source compilation and installation, see
[`xaur -S`](aur_sync.md). This page covers the separate host tools.

The host can inspect [AUR](https://wiki.archlinux.org/title/Arch_User_Repository)
package bases. It cross-builds eleven reviewed source snapshots for
the XilianOS i386 ABI. The on-board pacman performs local transactions.

| AUR base | Source release | Guest program |
| --- | --- | --- |
| [bgrep](https://aur.archlinux.org/packages/bgrep) | [bgrep](https://github.com/rsharo/bgrep/tree/bgrep-1.0) 1.0-1 | Find byte patterns in files or stdin and print matches, offsets or counts |
| [csvquote-git](https://aur.archlinux.org/packages/csvquote-git) | [csvquote](https://github.com/dbro/csvquote/tree/baf37fa4cccc656282551db4ea7ce4ec6b9c318e) 0.r52.baf37fa-1 | Protect delimiters in quoted CSV fields and undo escaping |
| [ddate](https://aur.archlinux.org/packages/ddate) | [ddate](https://github.com/bo0ts/ddate/tree/v0.2.2) 0.2.2-3 | Convert Gregorian dates to the Discordian calendar |
| [fex](https://aur.archlinux.org/packages/fex) | [fex](https://github.com/jordansissel/fex/tree/v2.0.0) 2.0.0-1 | Extract fields by number, group, range or nested selector |
| [grepcidr](https://aur.archlinux.org/packages/grepcidr) | [grepcidr](https://www.pc-tools.net/unix/grepcidr/) 2.0-1 | Filter IPv4 and IPv6 text in local files |
| [hello](https://aur.archlinux.org/packages/hello) | [GNU Hello](https://www.gnu.org/software/hello/) 2.12.3-1 | Print a greeting |
| [hexd](https://aur.archlinux.org/packages/hexd) | [hexd](https://github.com/FireyFly/hexd/tree/v1.1.0) 1.1.0-1 | Dump files or stdin with byte ranges and optional colors |
| [minised](https://aur.archlinux.org/packages/minised) | [minised](https://exactcode.com/site/open_source/minised/) 1.16-2 | Edit text from files or stdin, write to stdout |
| [qprint](https://aur.archlinux.org/packages/qprint) | [qprint](https://www.fourmilab.ch/webtools/qprint/) 1.1-1 | Encode or decode MIME quoted-printable data to stdout |
| [urlencode](https://aur.archlinux.org/packages/urlencode) | [urlencode](https://github.com/AquilaIrreale/urlencode/tree/v1.6.0) 1.6.0-1 | Encode and decode URL data |
| [xdump](https://aur.archlinux.org/packages/xdump) | [xdump](https://github.com/xfgusta/xdump/tree/v1.0.0) 1.0.0-1 | Read files as hex and ASCII |

## Build inside XilianOS

See [TinyCC](aur_tinycc.md) for a C and assembly example and an end-to-end
rot13 build. The [source client](aur_client.md) reads a local repository
prepared via Git on a host or populated with the [COM2 downloader](aur_network.md).
The [automatic profile](aur_config.md) and [POSIX extensions](aur_posix.md)
below apply to the separate host cross-compiler.

## Automatic C packages

Use the [automatic builder](../scripts/aur_auto.py) on the host for small,
trusted C programs, including packages outside the reviewed list. It needs Git, the
[xos-cc toolchain](compiler.md) and the PowerShell guest build tools.
It never runs a downloaded PKGBUILD, Makefile, configure step or hook.
Compiling C is **not sandboxed**. Review the source before building and
running it. Checksums supplied by the same upstream ensure consistency,
not authorship. Use a local snapshot to keep the reviewed bytes fixed.

```powershell
python -B scripts/xaur.py -Si rot13
python -B scripts/xaur.py --auto rot13
```

The last line prints a fresh directory under `build/auto/rot13/`. Set
`$out` to that directory. For an offline rebuild, run
`python -B scripts/xaur.py --auto rot13 --snapshot "$out/inputs"`.
A snapshot may also be a local AUR Git clone. Git input comes from HEAD,
ignoring working tree edits, and offline builds never download archives.
For external archives use a plain directory containing .SRCINFO and the
checksummed files under their AUR filenames.

Each output includes the original inputs, the i386 ELF, the local
`.pkg.tar`, the UART carrier and a manifest of SHA-256 digests, compiler
replacements, units, upstream licenses and Git revision when available.
Inspect notices and license compatibility before redistribution. The
runtime uses GPL3 and the package includes upstream license fields.
Automatic builds leave the reviewed `-S` catalog unchanged.

With the [guest pacman](pacman.md) staged, an empty inbox and a trusted
build, follow the [single package transfer](#one-extra-package) procedure
using `$out/pm_rot13.elf` and the argument `put`. After the transfer,
check the version and install in the XilianOS shell.

```text
pacman -Qpil /ram/local.pkg.tar
pacman -U --noconfirm /ram/local.pkg.tar
pacman -Qkk rot13
linux /ram/bin/rot13 XilianOS
```

For rot13 3-3 the last command prints `KvyvnaBF` followed by a space
and newline. This example uses arguments. Interactive EOF and arbitrary
binary stdin are outside this test.

### Build files and limits

The [target reader](../scripts/aur_targets.py) selects one C executable or
a source library. The manifest records the selected units, include paths,
defines, dependency order and lowering counts. Compare these with the
upstream build before relying on the result. The reader ignores command
lines, including any flags or code generation found only inside them.

| Input | Accepted declarations |
| --- | --- |
| No build file | All C units in the root and `src/`, with headers under those paths and `include/` |
| Makefile, makefile or GNUmakefile | Simple assignments and variable references, named targets with C or object prerequisites, explicit object rules and single-file implicit targets |
| CMakeLists.txt | Literal lists, `project`, `set`, `add_executable`, static library inputs, target sources, includes, compile definitions, selected C features and library names |
| Makefile.am | A sole target or a unique [package-name match](aur_config.md#accepted-declarations) in `bin_PROGRAMS` or `lib_LIBRARIES`, with its source list and basic flags |
| configure.ac or configure.in with Makefile.am or Makefile.in | Literal definitions and substitutions, selected header, function and type probes, generated config.h |

No M4, configure probes, arbitrary commands, custom build steps or package
hooks are executed. Unsupported directives, extra installed data, patches,
generated source and platforms needing a different ABI require review.
xos-cc controls architecture, optimization and ABI flags. Only restricted
compile definitions and local include paths are passed to the selected
project. See [compiler details](compiler.md).

* One matching base and package name, one executable. Up to 32 direct
  files or archives per project. Each is limited to 2 MiB, with
  4 MiB combined. One archive expands to at most 8 MiB under one root.
  No links or unsafe member paths. Up to 128 selected files and 8 MiB
  retained per project, at most 24 C units each and 64 across the build.
* The host accepts `.tar.gz`. Offline snapshots also support `.tar.xz`,
  `.tar.bz2` and the short names `.tgz`, `.txz` and `.tbz2` for gzip,
  XZ and bzip2 respectively. Supply the archive locally under its source
  name or `.SRCINFO` alias, such as `tool.tgz` for
  `tool.tgz::https://example.org/tool-1.tar.gz`. The alias selects
  the decoder. The host verifies the original archive digest before
  decoding. XZ and bzip2 inputs must each contain one complete stream
  with no trailing data. The XZ decoder has a 32 MiB memory limit.
  The [native client](aur_sync.md) receives the selected sources as
  gzip/ustar, so only the host needs the corresponding Python codec.
* Inputs need SHA-256, SHA-384 or SHA-512. A legacy digest alone is
  insufficient. The local catalog can supply an independent SHA-256 only
  when the exact .SRCINFO digest and source entry match a reviewed release.
  The manifest records that pin. Online sources come from AUR Git, GitHub
  tag archives or the catalog's pinned download locations. A plain offline
  snapshot can also supply a local file for an external archive URL.
* The linked ELF must pass layout and instruction checks and fit the
  guest pacman limit of 96 KiB. The [AUR runtime](../ports/aur/auto/)
  adds argument and environment access, short options, integer parsing,
  string functions, standard stream helpers, single-byte pushback,
  explicit-path `freopen` and integer stdout formatting. Its `scanf`
  accepts one bounded `%Ns`, and `sscanf` accepts one integer conversion.
  There is no complete glibc, floating point formatter or locale support.

### Static source dependencies

Use `--dep-root DIR` with a trusted local pool of snapshots. Each
`DIR/BASE/` has the same structure as a source snapshot. By default an
offline root looks in its own `deps/` subdirectory. To explicitly allow
recursive AUR downloads on an online build use `--fetch-deps`. This can
bring additional third-party code into the compiler. Check every input.

```powershell
python -B scripts/xaur.py --auto $name --snapshot $project --dep-root $pool
python -B scripts/xaur.py --auto $name --fetch-deps
```

The resolver traverses `depends` in dependency order, checks every version
constraint, rejects cycles and compiles shared dependencies once. Libraries
are linked into the application, without adding runtime dependencies to
pacman. Exact versions can include a release. Ordered comparisons use
dotted numeric components with an optional numeric release. This subset
does not implement the full Arch version comparison algorithm. There is
one candidate per base, at most twelve packages and six levels including
the root. The output saves all source inputs under `inputs/` for offline
replay. Unversioned glibc and gcc-libs labels request a static link against
the limited runtime. Common build tool labels are recognized without
installing them. No provider search, official Arch binary repository,
split packages or automatic fallback to a custom port is involved.

### Regression

With Unicorn, a full kernel, pacman and its bootstrap in `build/`, run
the following. Set `$bits` to the bitsample directory printed by the
second command. The optional RTL test also uses the PIE and device
[fixtures](uart_elf.md) and a local Xilian-32 hardware checkout.

```powershell
python -B tests/xaur.py
python -B tests/aur_auto.py --guest
python -B tests/aur_projects.py --guest
python -B tests/aur_libc.py
python -B tests/aur_auto_i386.py "$out"
python -B tests/compact_uart.py --auto-aur "$out" "$bits"
```

The [batch report](aur_batch.md) separates successful builds, installations
and functional probes. See [native packaging](aur_guest.md) to create
a pacman archive in the guest using an already linked ELF.

## Inspect and build on Windows

Use the [Git and MSYS2 makepkg toolchain](pacman.md#build-vercmp-with-git-and-makepkg)
in a clean checkout with Python 3.10 or newer. Run from the repository root.

```powershell
python -B scripts/xaur.py -Si hello
python -B scripts/xaur.py -Si yay
python -B scripts/xaur.py -S bgrep
python -B tests/makepkg_i386.py --package bgrep --check-only
python -B scripts/xaur.py -S fex
python -B tests/makepkg_i386.py --package fex --check-only
python -B scripts/xaur.py -S qprint
python -B tests/makepkg_i386.py --package qprint --check-only
python -B scripts/xaur.py -S csvquote-git
python -B tests/makepkg_i386.py --package csvquote --check-only
python -B scripts/xaur.py -S hexd
python -B tests/makepkg_i386.py --package hexd --check-only
python -B scripts/xaur.py -S minised
python -B tests/makepkg_i386.py --package minised --check-only
python -B scripts/xaur.py -S ddate
python -B tests/makepkg_i386.py --package ddate --check-only
python -B scripts/xaur.py -S grepcidr
python -B tests/makepkg_i386.py --package grepcidr --check-only
python -B scripts/xaur.py -S hello urlencode xdump --repo
python -B tests/aur_repo.py --check-only
python -B tests/makepkg_i386.py --package urlencode --check-only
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

`-S urlencode` checks revision `28099e30bb94f7723f484492b08523ec6450c03f`,
the recipe's SHA-512 checksum and release SHA-256
`485f53a4f219acd15f8f921837fb3238171c13758605158c408f98f88720755f`.
The [builder](../scripts/build_urlencode.ps1) adapts a private copy of
`src/main.c` to distinguish byte FF from EOF, initialize incomplete escapes
and use the local unsigned hex formatter. The [runtime](../ports/aur/urlencode/compat.c)
provides short options and validates each two-digit escape. It accepts
a leading `-f FILE` for regular files, so UART programs can finish without
waiting for stdin. Use `-u` for uppercase escapes or `-d` to decode. The
source is GPL-3.0-or-later and the combined port is GPL-3.0-only. Keep
the corresponding sources, notices and license with any distribution.

`-S grepcidr` checks the AUR metadata and recipe at
`eebb307fb2c9c20125ff604780a8421b999046df`. It uses HTTPS for the
[2.0 source archive](https://www.pc-tools.net/files/unix/grepcidr-2.0.tar.gz)
and verifies both the recipe SHA-512 and SHA-256
`61886a377dabf98797145c31f6ba95e6837b6786e70c932324b7d6176d50f7fb`.
The [i386 recipe](../ports/makepkg/grepcidr/PKGBUILD) uses a
[private copy](../scripts/build_grepcidr.ps1) of the upstream C file.
It starts with 64 patterns per array, grows them as needed, uses unsigned
IPv4 shifts and preserves an unterminated final line at a buffer boundary.
The [adapter](../ports/aur/grepcidr/compat.c) parses addresses in memory,
sorts patterns and supplies the subset of libc used by this program.
It needs no network access. Upstream grepcidr.c is GPL-2.0-or-later.
The combined executable is GPL-3.0-only.

`-S ddate` checks AUR revision `247e7574b2ecb651a06b0b9b137e57fc89bf8e54`.
The [local recipe](../ports/makepkg/ddate/PKGBUILD) uses the v0.2.2 release
through GitHub codeload with the independent SHA-256 pin
`d53c3f0af845045f39d6d633d295fd4efbe2a792fd0d04d25d44725d11c678ad`.
The AUR metadata says GPL. The upstream C file explicitly places its code
in the public domain. The combined XilianOS port is GPL-3.0-only.

The [builder](../scripts/build_ddate.ps1) retains the upstream calendar data,
`makeday` and `format` in a private source copy, bounds field formatting,
fixes implicit leap-day sections and avoids compiler-generated REP MOVS.
The [front end](../ports/aur/ddate/main.c) accepts `ddate [+format] DAY MONTH YEAR`
with years 1 through 9999. Use up to 48 format characters. There is no
automatic current date or random output on this target. The shell's own
input length limit still applies.

`-S csvquote-git` pins AUR revision `91e4cc229cc1b2350cd5688012a634533c538533`.
The VCS recipe tracks a moving branch. The adapter verifies the recipe,
its `provides` field, the full upstream commit, the snapshot archive,
`csvquote.c` and the [MIT notice](../ports/aur/csvquote/LICENSE.md).
The [local recipe](../ports/makepkg/csvquote/PKGBUILD) builds `csvquote`,
the name used by pacman. It excludes the `csvheader` shell helper.
[Preparation](../ports/aur/csvquote/prepare.py) adapts diagnostics, checks
read failures and embeds the license in the combined GPL-3.0-only ELF.

In an empty test session use `write /ram/csv 1,Qa,bQ` and then
`linux /ram/bin/csvquote -q Q /ram/csv`. The second comma becomes byte
`1f`. The result is `31 2c 51 61 1f 62 51`. The file stays unchanged.
Use a pipe to carry the raw bytes to `csvquote -u`. Avoid original data
with bytes `1e` or `1f`, which the decoder treats as escape markers.
The UART text console can filter control characters. With the fixtures
from the [pipe guide](pipes.md) and `pm_csvquote.elf`, run
`python -B tests/linux_pipe.py --packages --csvquote` to check both
programs in a guest pipeline after a local pacman install.

`-S hexd` pins AUR revision `cc1fd547b94758461254b26db7ae23e5e616ef29`.
The [host adapter](../scripts/xaur.py) checks the metadata, PKGBUILD,
v1.1.0 source archive, hexd.c and [MIT license](../ports/aur/hexd/LICENSE).
The [local recipe](../ports/makepkg/hexd/PKGBUILD) builds the upstream C
source with the GPL-3.0-only port and embeds the original license in the
ELF. [Preparation](../ports/aur/hexd/prepare.py) bounds ranges and column
counts and validates color values. The [adapter](../ports/aur/hexd/compat.c)
supports regular files and stdin. Use `-p` for plain text, `-P` to force
ANSI coloring and `-w4` for four bytes per row. Widths are 1 to 256.
For example, `hexd -p -w4 -r1+2` reads two bytes starting at offset one.
Desktop and serial display support for color escapes and UTF-8 varies.

`-S minised` checks AUR revision `bea88586546a2d036829c4b7724ad4e60cca7bd6`.
The [release](https://dl.exactcode.de/oss/minised/minised-1.16.tar.gz)
matches the x86_64 recipe's SHA256
`46e072d5d45c9fd3d5b268523501bbea0ad016232b2d3f366a7aad0b1e7b3f71`.
The [local recipe](../ports/makepkg/minised/PKGBUILD) passes that archive
to the [i386 builder](../scripts/build_minised.ps1) without invoking its
Makefile. [Preparation](../ports/aur/minised/prepare.py) checks sedcomp.c,
sedexec.c and sed.h, adapts input handling and bounds checks, and avoids
a bit-test instruction unavailable on the compact CPU. The original source
uses a [three-clause BSD-style license](../ports/aur/minised/LICENSE).
Keep that notice with binary distributions. The linked port uses GPL-3.0-only.

Use trusted ASCII expressions of up to 192 bytes in total. Input may be a
regular text file or stdin. The [adapter](../ports/aur/minised/compat.c)
rejects NUL bytes and overlong lines. Do not use -f, in-place editing or
file commands in scripts. The [pipeline runner](pipes.md) can filter output
from pacman or ddate on kernels with anonymous pipe support.

`-S fex` pins AUR revision `73f5d045162bc4d38054923f0b561dea37f87b8e`.
The adapter verifies Jordan Sissel's v2.0.0 archive, source, header,
[license notice](../ports/aur/fex/LICENSE) and version. The
[recipe](../ports/makepkg/fex/PKGBUILD) builds an i386 filter using
[local changes](../ports/aur/fex/prepare.py) for the small runtime.
The binary includes the original notice, change summary and
[Apache 2.0 text](../ports/aur/fex/Apache-2.0). Keep these with the
corresponding sources and the GPL-3.0-only XilianOS runtime.

Use `-f FILE` for an ordinary file, or omit it to read stdin. The line
limit is 4096 bytes. Embedded NUL bytes and regular expression selectors
are rejected. With `red:green:blue` as input, `:2` selects `green` and
`:{1,-1}` selects `red:blue`. The HD launcher has a narrower argument
alphabet. For `192.0.2.7` in `/ram/ip`, enter `-f /ram/ip .2` to select
the second field, `0`. A colon selector needs the shell.
Use [PIPELINE.ELF](pipes.md) with `pacman -Q fex | fex 2` from
`/ram/bin` to print the installed version from pacman's output.

`-S qprint` pins AUR revision `83c8a4b0f73ac923a415aaa603b2a1df02ef7e37`
and retrieves John Walker's 1.1 archive over HTTPS. The adapter checks the
archive, C source and [public domain notice](../ports/aur/qprint/COPYING).
The [local recipe](../ports/makepkg/qprint/PKGBUILD) uses
[reviewed edits](../ports/aur/qprint/prepare.py) and a compatibility layer
for file and stream I/O. Long options must match exactly. Invalid hex
digits no longer cause a negative shift, and diagnostics track the escape
position across paired line endings. Use `-d` to decode, `-e` to encode
and `-eb` for binary input. Input comes from one file or stdin. Output
goes only to stdout. A second filename is rejected.

`-S bgrep` pins AUR revision `e3737d62670751b5b3d87131514f6b3eeb8dec9e`.
The [source archive](https://github.com/rsharo/bgrep/archive/bgrep-1.0.tar.gz)
has SHA-256 `ba5ddae672e84bf2d8ce91429a4ce8a5e3a154ee7e64d1016420f7dc7481ec0a`.
The [cache tests](../tests/xaur.py) also compare the AUR recipe's legacy
MD5 checksum. The [local recipe](../ports/makepkg/bgrep/PKGBUILD) passes
the intact archive to the [builder](../scripts/build_bgrep.ps1). The
[compiler driver](compiler.md) compiles the prepared units and keeps
the license notice in the linked ELF. The
[preparation step](../ports/aur/bgrep/prepare.py) checks three C files and
one header under `bgrep-bgrep-1.0/src/`. It retains the upstream pattern
parser, overlapping search and hex display. The [i386 adapter](../ports/aur/bgrep/compat.c)
uses local option and integer parsing without bootstrapping gnulib.
The GPL-3.0-only executable includes the original
[two-clause BSD notice](../ports/aur/bgrep/LICENSE). Keep it with redistributions.

Search regular files or stdin using hex pairs, `??` for any byte, quoted
text or repeated groups. Put the options before the pattern. The expanded
pattern and each context length are limited to 4096 bytes. After-context
with `-A` or `-C` needs seekable input. Recursive directory search is
unavailable. Use a named file on an unattended UART. A match returns 0,
no match returns 1 and an error returns 2.

For all eleven ports the local PKGBUILD and makepkg configuration must match
the selected XilianOS commit. The builds never source the downloaded
PKGBUILD. Use `--fetch-only` to populate the revision-specific cache under `build/aur`.
If upstream changes, review the new version before changing the pins.
A previously populated cache can be checked and reused without network access.

```powershell
python -B scripts/xaur.py -S bgrep --offline
wsl -d Ubuntu --exec python3 -B tests/bgrep_wsl.py build/makepkg_bgrep.elf -v
python -B scripts/xaur.py -S fex --offline
wsl -d Ubuntu --exec python3 -B tests/fex_wsl.py build/makepkg_fex.elf -v
python -B scripts/xaur.py -S qprint --offline
wsl -d Ubuntu --exec python3 -B tests/qprint_wsl.py build/makepkg_qprint.elf -v
python -B scripts/xaur.py -S csvquote-git --offline
wsl -d Ubuntu --exec python3 -B tests/csvquote_wsl.py build/makepkg_csvquote.elf -v
python -B scripts/xaur.py -S hexd --offline
wsl -d Ubuntu --exec python3 -B tests/hexd_wsl.py build/makepkg_hexd.elf -v
python -B scripts/xaur.py -S minised --offline
wsl -d Ubuntu --exec python3 -B tests/minised_wsl.py build/makepkg_minised.elf -v
python -B scripts/xaur.py -S ddate --offline
wsl -d Ubuntu --exec python3 -B tests/ddate_wsl.py build/makepkg_ddate.elf -v
python -B scripts/xaur.py -S grepcidr --offline
wsl -d Ubuntu --exec python3 -B tests/grepcidr_wsl.py build/makepkg_grepcidr.elf -v
python -B scripts/xaur.py -S hello urlencode xdump --offline --repo
wsl -d Ubuntu --exec python3 -B tests/urlencode_wsl.py build/makepkg_urlencode.elf -v
python -B tests/xaur.py -v
wsl -d Ubuntu --exec python3 -B tests/hello_wsl.py -v
wsl -d Ubuntu --exec python3 -B tests/xdump_wsl.py build/makepkg_xdump.elf -v
```

The WSL tests run the same i386 ELFs under Linux. They check option
handling, failed writes and all 256 byte values for hexd, xdump and urlencode.
For an instruction-level check use the [compact RTL replay](uart_elf.md#compact-rtl-replay)
with `--hello --urlencode --xdump --grepcidr --ddate --repo`.

The [local recipe](../ports/makepkg/hello/PKGBUILD) uses the original C file,
the project's int 0x80 runtime and a [small compatibility layer](../ports/aur/hello/compat.c)
for GNU interfaces. The port uses the C locale and full option names.
There are no translation catalogs or general gnulib implementation.
The GNU source remains GPL-3.0-or-later. The combined port uses GPL-3.0-only
project code. Keep the complete corresponding sources and license if
redistributing. Do not publish the raw host archive with its build metadata.

## Install by name

`--repo` creates `build/pm_aur.elf` with the normalized archives from the
selected builds. The host verifies every source before starting makepkg.
The bundle accepts one to eight distinct single-program ports and at most
256 KiB of archives. Only the eleven names above have reviewed recipes.
The host never runs the external AUR shell scripts.

For the eight-program bundle, use the following commands instead of the
three-program example. Each `--repo` build replaces the host carrier.
The second line only verifies its contents. The third runs a disposable
Unicorn guest with the full kernel and pacman bootstrap, installs eight
programs in two transactions, checks each group, runs csvquote, ddate, minised,
hexd and grepcidr from the desktop and removes the packages.

```powershell
python -B scripts/xaur.py -S csvquote-git ddate grepcidr hello hexd minised urlencode xdump --repo
python -B tests/aur_repo.py --check-only --ports csvquote-git ddate grepcidr hello hexd minised urlencode xdump
python -B tests/aur_repo.py --desktop --ports csvquote-git ddate grepcidr hello hexd minised urlencode xdump
```

On a full kernel with [pacman staged](pacman.md), use an idle shell and
an empty or absent `/ram/repo`. Close the serial console before transfer.
Check for `Repository ready` and `Exit 0` before attaching again.

```powershell
pwsh -NoProfile -File scripts/run_elf.ps1 -Port COM4 -File build/pm_aur.elf -Arguments sync
pwsh -NoProfile -File scripts/boot.ps1 -Port COM4 -Attach
```

`sync` creates `/ram/repo/NAME.pkg.tar` with exclusive writes and verifies
each file. On failure it attempts to undo only its own creations. A path
collision refuses the transfer. Another archive with the same package name
under a different filename can still make the repository ambiguous. Inspect
the listing before installation. The files are volatile.

```text
pacman -Sl
pacman -S --noconfirm hello urlencode xdump
pacman -Qkk hello urlencode xdump
linux /ram/bin/hello -g XilianOS
linux /ram/bin/urlencode -f /ram/pm.conf
linux /ram/bin/xdump -w 4 /ram/pm.conf
```

For the eight-program bundle, run these commands after syncing it into a
fresh test session. The first calendar example prints `St. Tib's Day, 3190 YOLD`
and returns 0. The second rejects a nonexistent date and returns 255.

```text
pacman -S --noconfirm csvquote ddate grepcidr hello
pacman -S --noconfirm hexd minised urlencode xdump
pacman -Qkk csvquote ddate grepcidr hello
pacman -Qkk hexd minised urlencode xdump
linux /ram/bin/hexd -p -w4 /ram/pm.conf
linux /ram/bin/minised s/options/XOS/ /ram/pm.conf
linux /ram/bin/ddate 29 2 2024
linux /ram/bin/ddate 29 2 2023
```

The shell accepts up to eight words including the command name. Omit
`csvquote-git` from the host commands and `csvquote` from the guest
commands for seven programs. For six, also omit hexd. For five ports in
one transaction remove minised from that list. Exclude ddate from those
five for the four-port regression. Keep the remaining names in the same order.
To try grepcidr, create a new text file in an empty
test session with `write /ram/ip 192.0.2.7`. Run
`linux /ram/bin/grepcidr -c 192.0.2.7 /ram/ip` and expect `1` and exit
status 0. Changing the filter to `192.0.2.8` gives `0` and status 1.
Always specify a file for unattended use. The desktop accepts the same
arguments in the [confirmation dialog](desktop.md#program-arguments).

For a configuration containing `[options]` and LF, urlencode prints
`%5boptions%5d%0a`. In the [HD launcher](desktop.md#program-arguments)
select urlencode, enter `-f /ram/pm.conf` with F11 and confirm with F10.
`pacman -R --noconfirm hello urlencode xdump` removes those installations
and leaves the repository available for later use. For all eight, use
`pacman -R --noconfirm csvquote ddate grepcidr hello` and then
`pacman -R --noconfirm hexd minised urlencode xdump`.

### One extra package

Use `--inbox BASE` with `--repo` to build one more distinct program
alongside the catalog. All sources must pass verification before any
build begins. The separate archive consumes no catalog slot and does
not appear in `pacman -Sl`. The local database can track all eleven programs.

```powershell
python -B scripts/xaur.py -S csvquote-git ddate grepcidr hello hexd minised urlencode xdump --repo --inbox qprint
python -B tests/aur_repo.py --desktop --inbox qprint --ports csvquote-git ddate grepcidr hello hexd minised urlencode xdump
```

The second command uses a disposable guest. For manual use, sync the
eight-program catalog and install both groups as above. With the serial
console closed, an empty inbox and sufficient RAMFS space, transfer the
separate package.

```powershell
pwsh -NoProfile -File scripts/run_elf.ps1 -Port COM4 -File build/pm_qprint.elf -Arguments put
pwsh -NoProfile -File scripts/boot.ps1 -Port COM4 -Attach
```

Continue only after `Saved /ram/local.pkg.tar` and `Exit 0`. Check the
package name and version before installing. Use a fresh input path.

```text
pacman -Qpil /ram/local.pkg.tar
pacman -U --noconfirm /ram/local.pkg.tar
pacman -Qkk qprint
write /ram/qp X=69lian=21
linux /ram/bin/qprint -d /ram/qp
```

The decoded text is `Xilian!`. Remove only your own inbox and input files.
Use `pacman -R --noconfirm qprint` to uninstall it. To install qprint by
name instead, replace `ddate` with `qprint` in the host catalog and shell
install commands, and omit `--inbox`. Use a fresh repository for that case.

### Ten programs in one session

The host accepts several distinct names after a single `--inbox`.
All are verified before compilation. The eight packages in `pm_aur.elf`
stay unchanged. Each extra archive is a separate `put` followed by a
local transaction. This keeps the eight-entry catalog intact.

```powershell
python -B scripts/xaur.py -S csvquote-git ddate grepcidr hello hexd minised urlencode xdump --repo --inbox qprint fex
python -B tests/aur_repo.py --desktop --inbox qprint fex --ports csvquote-git ddate grepcidr hello hexd minised urlencode xdump
```

The second command uses a disposable guest. For manual use, complete
the qprint procedure above and keep it installed. Remove your own
`/ram/local.pkg.tar` after a successful check. Repeat the transfer with
`pm_fex.elf` and check for `Saved /ram/local.pkg.tar` and `Exit 0` before
running the commands below. Use an unused file path for the example.
RAMFS has 64 entries, including package metadata, locks and directories.
Leave space for transactions by removing your own temporary inputs.

```text
pacman -Qpil /ram/local.pkg.tar
pacman -U --noconfirm /ram/local.pkg.tar
pacman -Qkk fex
write /ram/fields red:green:blue
linux /ram/bin/fex -f /ram/fields :2
linux /ram/bin/fex -f /ram/fields :{1,-1}
```

To include fex in the name catalog instead, use a fresh repository,
replace `ddate` with `fex` in the eight-port commands and omit `--inbox`.

### Eleven programs in one session

Build the original eight catalog entries and three separate packages.
The second command verifies the artifacts. The third installs all eleven
in a disposable Unicorn guest with the HD kernel and pacman bootstrap.

```powershell
python -B scripts/xaur.py -S csvquote-git ddate grepcidr hello hexd minised urlencode xdump --repo --inbox qprint fex bgrep
python -B tests/aur_repo.py --check-only --inbox qprint fex bgrep --ports csvquote-git ddate grepcidr hello hexd minised urlencode xdump
python -B tests/aur_repo.py --desktop --inbox qprint fex bgrep --ports csvquote-git ddate grepcidr hello hexd minised urlencode xdump
```

The [guest regression](../tests/aur_repo.py) passed with all eleven
installed. It checks that `pacman -Sl` still lists eight entries after
each local transaction, verifies every package with `-Qkk` and removes the
test installations. In the HD launcher, searching for `grep` finds bgrep
and grepcidr. Selecting bgrep and entering `-c 2e /ram/ip` counts the three
dots in `192.0.2.7`. The test compares the search, confirmation and output
frames. The Tang Nano 20K test below exercised bgrep separately over UART.

For manual installation use a fresh session. The eleven programs, resident
pacman, database and eight repository archives occupy 62 of the 64 RAMFS
entries in this setup. After the qprint and fex checks above, leave them
installed and remove your own test inputs and transfer file. Transfer
`build/pm_bgrep.elf` with `-Arguments put` as in the
[single package example](#one-extra-package). Check for
`Saved /ram/local.pkg.tar` and `Exit 0`. Inspect the archive first, then
install only if it reports `bgrep` version `1.0-1` for i386.

```text
pacman -Qpil /ram/local.pkg.tar
pacman -U --noconfirm /ram/local.pkg.tar
pacman -Qkk bgrep
```

After successful verification, remove your transfer file. Use an unused
path for the sample. The count is `2`, the offsets are `00000000` and
`00000004`, and the final search prints `0` with exit status 1.

```text
rm /ram/local.pkg.tar
write /ram/bytes XOS-XOS
linux /ram/bin/bgrep -c 584f53 /ram/bytes
linux /ram/bin/bgrep -b 58??53 /ram/bytes
linux /ram/bin/bgrep -c 00 /ram/bytes
cat /ram/bytes
```

The [live test](../tests/makepkg_live.ps1) passed these three searches on
the Tang Nano 20K in a private RAMFS directory. It checked the input was
unchanged, verified the installed ELF and removed its own files.

## Try it on a running board

Use an idle shell with the [resident client](pacman.md) already staged.
The test sends the new client separately over UART, uses a unique test
root in RAMFS, checks the installed bytes and runs the programs. It
removes the test packages and directory and restores the original view.
Use `-Package aur` with exactly `hello urlencode xdump` in that order.
The shorter list fits the private test root and UART line limit together.
Rebuild that carrier if you selected a larger bundle above.
This checks listing, installation by name, integrity, exact ELF bytes,
program output and removal in one private repository. The single-package
tests use the separate inbox workflow.

```powershell
pwsh -NoProfile -File scripts/stage_pacman.ps1 -BuildOnly
pwsh -NoProfile -File tests/makepkg_live.ps1 -Port COM4 -Package aur
pwsh -NoProfile -File tests/makepkg_live.ps1 -Port COM4 -Package urlencode
pwsh -NoProfile -File tests/makepkg_live.ps1 -Port COM4 -Package hello
pwsh -NoProfile -File tests/makepkg_live.ps1 -Port COM4 -Package xdump
pwsh -NoProfile -File tests/makepkg_live.ps1 -Port COM4 -Package grepcidr
pwsh -NoProfile -File tests/makepkg_live.ps1 -Port COM4 -Package ddate
pwsh -NoProfile -File tests/makepkg_live.ps1 -Port COM4 -Package csvquote
pwsh -NoProfile -File tests/makepkg_live.ps1 -Port COM4 -Package hexd
pwsh -NoProfile -File tests/makepkg_live.ps1 -Port COM4 -Package minised
pwsh -NoProfile -File tests/makepkg_live.ps1 -Port COM4 -Package qprint
pwsh -NoProfile -File tests/makepkg_live.ps1 -Port COM4 -Package fex
pwsh -NoProfile -File tests/makepkg_live.ps1 -Port COM4 -Package bgrep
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
