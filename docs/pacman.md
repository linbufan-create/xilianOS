# pacman on XilianOS

XilianOS runs a **local port of pacman 3.5.4** as a static i386 Linux
executable. It uses the upstream query, database, sync, upgrade and removal frontends and
libalpm's local database and transaction state machine. The source comes from the
[Arch release archive](https://sources.archlinux.org/other/pacman/pacman-3.5.4.tar.gz).
Use trusted ustar packages (raw or gzip) and a small private database.
Install or upgrade by name with `-S` from the [offline repository](#offline-repository)
or pass [local archives](#installing-several-local-archives) to `-U`.
Use [`-Su`](#offline-system-upgrade) to replace several installed
versions together. Named `-S` and `-U` replace one at a time. There is no
network sync, signature check, xz or zstd support, or compatibility with
current Arch repository binaries. The guest and kernel share privileges.
A package can contain executable code.

## Start a session

Use the full kernel built from this branch, running on the Tang Nano 20K.
The [UART ELF transport](uart_elf.md) and INT 80h are required. Close the
serial terminal before staging. Choose the correct COM port. In PowerShell
run the first command once per fresh kernel session. Use only the second
command to reconnect if pacman is already present. If you have a
[development snapshot](xenv.md), you can skip staging and restore the
client and its database together with the SDK.

```powershell
pwsh -NoProfile -File scripts/stage_pacman.ps1 -Port COM4
pwsh -NoProfile -File scripts/boot.ps1 -Port COM4 -Attach
```

At the board prompt try these commands.

```text
pacman -Q
pacman -Qq
pacman -Ql pacman
pacman -Qql pacman
pacman -Qo /ram/bin/pacman
pacman -Qi pacman
pacman -Q ghost
```

On a fresh installation the first command reports `pacman 3.5.4-1`. The
file list includes `/ram/bin/pacman` and `/ram/pm.conf`. The last command
should report that the package was not found and return 1. The shell
[looks up the executable](../kernel/pkg.c) at a fixed location, then runs
the normal ELF loader and Linux entry path. The same guest can be launched
with `linux /ram/bin/pacman -Q`. Neither launch transfers a second ELF.
The [XPM catalog](packages.md) remains independent.

The [bootstrap guest](../ports/pacman/bootstrap.c) creates the executable,
configuration and `/ram/db/local/pacman-3.5.4-1/{desc,files}` directly.
This is a one-time manual bootstrap, separate from pacman transactions.
It can share an existing `/ram/bin` directory. It refuses collisions with
the database directory, configuration or executable, creates new files
exclusively, checks the bytes and EOF, and rolls back its own creations
on failure. The executable is written last with mode 0755. No Flash or
SD writes are involved. RAMFS lasts until the kernel restarts.

| Board shell | Cyrene System view |
| --- | --- |
| ![Query results](display/pacman-shell.png) | ![RAMFS status](display/pacman-system.png) |

These images replay the board's text memory and wide drawing buffer through
the Xilian-32 video RTL. The last lines of the shell image are the capture
commands. These are digital checks, independent of a physical display.

## Build GNU Hello and test larger packages

The [AUR host adapter](aur.md) builds eleven reviewed i386 ports. The
[offline repository](aur.md#install-by-name) holds csvquote, ddate, grepcidr,
GNU Hello, hexd, minised, urlencode and xdump in this example. Install them
in two groups to fit the shell's argument limit. For the other three packages
use a separate `put` and `pacman -U` transaction for each archive.

```powershell
python -B scripts/xaur.py -S csvquote-git ddate grepcidr hello hexd minised urlencode xdump --repo --inbox qprint fex bgrep
```

The [eleven-program walkthrough](aur.md#eleven-programs-in-one-session)
covers inbox reuse, RAMFS space and verification. The combined installation
and desktop test passed in Unicorn. A separate Tang Nano 20K test installed
`bgrep 1.0-1`, checked counts and byte offsets, then removed the test package.
The port reads regular files or stdin, with up to 4096 bytes per expanded
pattern. Keep the [upstream BSD notice](../ports/aur/bgrep/LICENSE) with
the GPL-3.0-only executable.

The [pipeline example](pipes.md) filters pacman query output with minised.
To exercise the payload limit with a real executable, use a freshly built
client in a separate test package called `pmclient`. It contains a second
copy of the client under a different name. The live test sends a current
client over UART and runs the newly installed copy to query the existing
database. The resident executable and bootstrap record are left intact.

```powershell
pwsh -NoProfile -File scripts/stage_pacman.ps1 -BuildOnly
python -B scripts/pacman_demo.py --client
python -B tests/makepkg_i386.py --package pmclient --check-only
pwsh -NoProfile -File tests/makepkg_live.ps1 -Port COM4 -Package pmclient
```

Use the live command only on an idle shell with a staged pacman.
An older resident client still enforces its own lower payload limit.
The 96 KiB limit applies per package. The client reserves up to 2 MiB
for eight new archives and eight rollback snapshots together. Actual
RAMFS space for the files, database and archives is a separate limit.

## Build vercmp with Git and makepkg

The PC runs Git and [MSYS2 makepkg](https://www.msys2.org/wiki/Creating-Packages/).
XilianOS runs the actual i386 pacman client, libalpm and installed program.
This recipe builds the [upstream version comparator](#version-comparison-utility)
from pacman 3.5.4. It accepts no external PKGBUILD and does not resolve
[AUR packages](https://wiki.archlinux.org/title/Arch_User_Repository).

Use a trusted Git checkout on Windows with the normal XilianOS build
tools, host GCC and MSYS2 makepkg. The [build script](../scripts/makepkg_vercmp.py)
defaults to `C:/msys64`. Use `--msys PATH` for another installation.
The first build uses the verified pacman source cache or downloads the
pinned release. For an offline build supply `--archive PATH` to the same
tarball. No system packages are installed or upgraded.

```powershell
python -B scripts/makepkg_vercmp.py
python -B tests/makepkg_i386.py --check-only
```

1. Git exports the committed XilianOS port, C library and compiler scripts
   at HEAD. The builder checks the exported files against the checkout.
   Commit changes to those inputs before rebuilding this package.
2. [PKGBUILD](../ports/makepkg/vercmp/PKGBUILD) checks the two source
   archives and invokes [build_vercmp.ps1](../scripts/build_vercmp.ps1)
   in its private build tree. The [configuration](../ports/makepkg/vercmp/makepkg.conf)
   sets the i386 target for this one job. No Windows native executable
   is shipped as a Linux program.
3. The build keeps the original MSYS2 archive in the printed private
   directory under `build/`. It can contain host build information.
   Only the reviewed `bin/vercmp` payload and board metadata are repacked
   in ustar format. The adapter rejects unexpected members, changed bytes,
   dependencies and conflicting metadata. It restores the recipe's `0755`
   mode after verifying the bytes, since MSYS2 may store the ELF as `0644`.
4. The [layout checker](uart_elf.md#offline-layout-check) tests the
   current loader and entry stack without executing the guest. The
   build publishes `build/makepkg_vercmp.elf`, `build/vercmp-3.5.4-1-i386.pkg.tar`
   and `build/pm_vercmp.elf`. The last is a UART transport containing the
   board archive. It also supports byte comparison after installation.

### Install in the current session

With the current pacman already staged and no file at `/ram/local.pkg.tar`,
close the terminal and send the package. The transfer refuses to overwrite
an existing file.

```powershell
pwsh -NoProfile -File scripts/run_elf.ps1 -Port COM4 -File build/pm_vercmp.elf -Arguments put
pwsh -NoProfile -File scripts/boot.ps1 -Port COM4 -Attach
```

In the board shell run the following commands. The comparison prints `-1`.

```text
pacman -Qpil /ram/local.pkg.tar
pacman -U --noconfirm /ram/local.pkg.tar
pacman -Qkk vercmp
linux /ram/bin/vercmp 1.9-1 1.10-1
```

The installed program stays in RAMFS until removal or restart.
`pacman -R --noconfirm vercmp` removes it and its records. The input
archive stays in place.

### Check without changing the installed package set

After building the package and the full kernel, run the following tests.
The emulated test needs Unicorn. The live test expects an idle board
with a staged client and an available serial port.

```powershell
pwsh -NoProfile -File scripts/stage_pacman.ps1 -BuildOnly
python -B tests/makepkg_adapter.py
python -B tests/makepkg_i386.py build/XilianOS.bin
pwsh -NoProfile -File tests/makepkg_live.ps1 -Port COM4
```

The board test runs the freshly built client via UART against a new,
private RAMFS root. It checks the installed file list and fingerprint,
compares the complete program against the archive, executes three version
comparisons from the installed path, then removes the test package and
its private directory. The resident executable and database stay in place.

## Build cat and head

The [xostext recipe](../ports/makepkg/xostext/PKGBUILD) packages
[cat](../apps/tools/cat.c) and [head](../apps/tools/head.c) as two
individual Linux i386 ELF executables. They are small XilianOS tools.
The recipe needs no external source download. Both use the i386 entry
stack and `int 0x80` directly. The [shared builder](../scripts/makepkg_xos.py)
accepts only `vercmp` and `xostext`. It checks each executable against the
compiler output and limits their combined size to 96 KiB. MSYS2 build
information stays in a private build directory.

```powershell
python -B scripts/makepkg_xos.py xostext
python -B tests/makepkg_i386.py --package xostext --check-only
```

The outputs in `build/` are `makepkg_cat.elf`, `makepkg_head.elf`,
`xostext-1.0-1-i386.pkg.tar` and `pm_xostext.elf`. With an idle, staged
board and a freshly built `build/pacman.elf`, test in a temporary root
using `pwsh -NoProfile -File tests/makepkg_live.ps1 -Port COM4 -Package xostext`.
The test verifies both files, checks ownership, reads the existing
configuration and removes its own installation. To use the tools for the
rest of a RAMFS session, transfer `pm_xostext.elf` with `-Arguments put` as
[above](#install-in-the-current-session). The transfer requires a free
`/ram/local.pkg.tar`. Run the following commands in the shell.

```text
pacman -Qpil /ram/local.pkg.tar
pacman -U --noconfirm /ram/local.pkg.tar
pacman -Qkk xostext
linux /ram/bin/cat /ram/pm.conf /ram/pm.conf
linux /ram/bin/head -n 1 /ram/pm.conf
pacman -R --noconfirm xostext
```

The explicit executable path avoids the shell's built-in `cat`. Both
programs read regular files only. `cat` concatenates one or more inputs
and continues after an input error with final status 1. `head` defaults
to ten lines and accepts `-n` with an unsigned decimal count. Neither
waits for standard input. For host coverage, run `tests/cat_wsl.py` and
`tests/head_wsl.py` with Python 3 under Ubuntu, then use
`python -B tests/makepkg_i386.py --package xostext` with the full kernel
and Unicorn. The latter checks private and session installations, a
duplicate transfer, file lists, error returns, execution and cleanup.

## Local transactions

With the current client staged, close the terminal, then build and transfer
a sample package from the repository root. The [demo builder](../scripts/pacman_demo.py)
compiles the [uname probe](../apps/tools/uname.c) for Linux i386, builds
`machine-1.0-1-i386.pkg.tar` and embeds its bytes in a transfer guest.
The [guest](../ports/pacman/deliver.c) exclusively creates
`/ram/local.pkg.tar` and verifies it byte for byte. It leaves installation
and database operations to the separate pacman executable on the board.

```powershell
python -B scripts/pacman_demo.py
pwsh -NoProfile -File scripts/run_elf.ps1 -Port COM4 -File build/pm_deliver.elf -Arguments put
pwsh -NoProfile -File scripts/boot.ps1 -Port COM4 -Attach
```

For gzip, substitute `build/pm_deliver_gzip.elf` above and
`/ram/local.pkg.tar.gz` in the archive queries and install command below. This transport
carries only compressed package bytes. The i386 pacman executable on the
board decompresses them and validates the archive before installation.

### Inspecting an archive

With the current client, inspect one or more trusted packages before
installation. The archive can be outside the offline repository. The
filename need not match the package name or have a particular extension.

```text
pacman -Qp /ram/local.pkg.tar
pacman -Qpil /ram/local.pkg.tar
pacman -Qplq /ram/local.pkg.tar
```

For the `machine` example, the first command reports `machine 1.0-1`.
The second shows the archive's name, version, dependencies, unpacked
payload size, architecture and description, followed by its file list.
The third prints just `/ram/bin/machine`, even before that path exists.

- `-Qp` or `--query --file` reads the supplied archive directly. `-Qpq`
  prints only names. `-Qpi` shows metadata. `-Qpl` lists each payload
  path prefixed by its package name. `-r ROOT` changes the displayed
  destination prefix, leaving the input path unchanged.
- The guest parses and validates the whole archive, including compressed
  data. It never locks the database, scans the repository, runs a member
  or writes files. It uses the same archive format limits as `-U`.
  Inspection does not verify signatures, check installed dependencies or
  guarantee that a destination is free.
- Targets are processed in order, including repeated paths. An unreadable
  or invalid input reports an error on stderr. Remaining inputs still run
  and the command returns 1. Keep the full board command within 63
  characters and eight arguments including `pacman`.
- Combining `-p` with `-k`, `-o`, `-m`, `-t` or `-u` is invalid. Use `-q`
  with the summary or file list only. Installed-package checks such as
  `-Qkk` still take package names.

### Installing the inspected package

Use a fresh package name and path at the board prompt. Repeating the
install with the same version will leave the existing file untouched.

```text
pacman -U --noconfirm /ram/local.pkg.tar
pacman -Q machine
pacman -Ql machine
pacman -Qk machine
pacman -Qkk machine
linux /ram/bin/machine -m
pacman -R --noconfirm machine
pacman -Q machine
```

Expect `machine 1.0-1`, `/ram/bin/machine` and `i386` before removal.
The final lookup should return 1. The original tar stays in RAMFS. To send
a different package, first move to a fresh session or explicitly remove only
your own previous archive. To transfer an existing, trusted archive instead
of the demo, these commands wrap its bytes without extracting it on the PC.
The `--archive` option accepts either format. The guest selects the filename
from the gzip magic bytes and refuses to overwrite an existing archive.

```powershell
python -B scripts/pacman_demo.py --archive path/to/program.pkg.tar
pwsh -NoProfile -File scripts/run_elf.ps1 -Port COM4 -File build/pm_transfer.elf -Arguments put
```

An older query-only session can run the new client without replacing the
resident program or restarting. Build with `python -B scripts/build_pacman.py`
and run each operation over UART with the terminal closed, for example
`pwsh -NoProfile -File scripts/run_elf.ps1 -Port COM4 -File build/pacman.elf -Arguments "-Q"`.
To compare both clients without replacing either file, run
`pwsh -NoProfile -File tests/pacman_live.ps1 -Port COM4 -Resident -UartClient`.
It queries the resident program, streams the freshly built client over UART
for three read-only queries and rechecks the original program. This requires
an existing trusted bootstrap in RAMFS.

### Changing file modes

The [numeric chmod tool](../apps/tools/chmod.c) is a standalone Linux
i386 program. Use a kernel with syscall 15, a staged pacman and a free
`/ram/local.pkg.tar.gz` inbox. Close the serial terminal for the transfer.

```powershell
python -B scripts/pacman_demo.py --chmod
pwsh -NoProfile -File scripts/run_elf.ps1 -Port COM4 -File build/pm_chmod_gzip.elf -Arguments put
pwsh -NoProfile -File scripts/boot.ps1 -Port COM4 -Attach
```

After installation, substitute the path of an existing RAMFS file you own.

```text
pacman -U --noconfirm /ram/local.pkg.tar.gz
pacman -Qkk chmod
linux /ram/bin/chmod 600 /ram/example
```

Use three octal digits, optionally prefixed with a zero, and one path.
For a name starting with a dash, use `./-name`. The utility does not
recurse or accept symbolic modes or special bits. It exits with 0 on
success, 2 for invalid syntax and 1 on syscall failure. A kernel without
`chmod` reports that the call is unavailable. On XilianOS these mode bits
are single-user metadata and affect launcher eligibility.

The [kernel test](../tests/pacman_chmod.py) installs this tool and a
data package. It changes the data file from `0644` to `0600`, checks that
`-Qk` finds the file but `-Qkk` detects the change, and requires both
removal preview and commit to refuse the modified package. It restores
the recorded mode, checks the contents and removes both packages.

### Installing multiple programs

The `xostools` demo builds four independent static Linux i386 ELFs from
[apps/tools](../apps/tools/). Use a session with the current client and
without any of these paths in `/ram/bin/`. The names overlap with XPM's
built-in tools. An existing file blocks the whole installation.

```powershell
python -B scripts/pacman_demo.py --tools
pwsh -NoProfile -File scripts/run_elf.ps1 -Port COM4 -File build/pm_tools_gzip.elf -Arguments put
pwsh -NoProfile -File scripts/boot.ps1 -Port COM4 -Attach
```

In the board shell, use absolute paths to launch each program through
the Linux loader. The XPM database remains independent.

```text
pacman -U --noconfirm /ram/local.pkg.tar.gz
pacman -Ql xostools
pacman -Qk xostools
pacman -Qkk xostools
linux /ram/bin/echo Tang Nano 20K
linux /ram/bin/id
linux /ram/bin/uname -m
linux /ram/bin/wc -c /ram/local.pkg.tar.gz
pacman -R --noconfirm xostools
```

The file list is sorted by path regardless of tar order. Expect four files
and no missing members before removal. The `wc` result should match the
size of `build/xostools-1.0-1-i386.pkg.tar.gz` in bytes. Removing the package
leaves the transferred archive in place.

### Offline repository

Use `pacman -Sl` to see the packages under `/ram/repo`. `-Slq` prints
only names. The full listing marks an exact local version as `[installed]`
and another installed version as `[installed: VERSION]`. The equivalent
long options are `--sync --list` and `--sync --list --quiet`.

Use `pacman -Ss message` to find a program by name or description before
installing it. Each term must appear in at least one of the two fields.
Matching uses case-insensitive ASCII substrings. Punctuation is literal,
so `.*` does not select everything. Leave off all terms to show every
package. `-Ssq` prints just the matching names. No matches produce no
output and exit status 1. Each term accepts 1 to 127 printable ASCII
bytes, subject to the shell's shorter command line limit.

`pacman -Si motd-data motd` takes one or more exact, case-sensitive
package names. It prints each record in argument order with its version,
direct dependencies, unpacked file bytes, architecture and description.
Missing descriptions and empty dependency lists display as `None`.
A missing name gives an error and exit status 1, while other valid names
still print. The long forms are `--sync --search` and `--sync --info`.
These queries read the entire directory and the local package cache
without starting a transaction or creating a lock.

For a reproducible example, start with the current resident pacman and
unused inbox names. Close the serial terminal before sending the archives.
The first contains a text file. The second contains a static Linux i386
executable that needs the text file.

```powershell
python -B scripts/pacman_demo.py --motd
pwsh -NoProfile -File scripts/run_elf.ps1 -Port COM4 -File build/pm_motd_data.elf -Arguments put
pwsh -NoProfile -File scripts/run_elf.ps1 -Port COM4 -File build/pm_motd_gzip.elf -Arguments put
pwsh -NoProfile -File scripts/boot.ps1 -Port COM4 -Attach
```

On the board, create a fresh directory and copy both inputs into it.
The shell's `cp` refuses to overwrite an existing destination. Package
names come from `.PKGINFO`, independent of the archive's filename.

```text
mkdir /ram/repo
cp /ram/local.pkg.tar.gz /ram/repo/app.pkg.tar.gz
cp /ram/local.pkg.tar /ram/repo/data.pkg.tar
pacman -Sl
pacman -Ssq MOTD WelCome
pacman -Si motd-data motd
pacman -S --noconfirm motd
pacman -Ss message
pacman -Qo /ram/bin/motd
pacman -Qoq /ram/bin/motd.txt
pacman -Qi motd-data
pacman -Qkk motd motd-data
pacman -Sl
pacman -T motd motd-data>=1.9
linux /ram/bin/motd
```

The first search finds `motd-data`. Its name matches `MOTD` and its
description contains `Welcome`. The information view shows a 29-byte text
file in that package and a `motd-data>=1.9` requirement in `motd`.
The first install prints `installed motd-data 1.10-1` and then
`installed motd 1.0-1`. The executable belongs to `motd`. Its text file
belongs to `motd-data`. The local information query shows `motd` in the
`Required By` row. Remove the program first to release that dependency.
The program prints `Welcome to XilianOS, Cyrene!`.
On the HD kernel, you can also launch it from the
[Apps menu](desktop.md#finding-and-launching-applications). Open `gui`,
press F9 and then F11, search for `motd` and check the path before F10.
Press Enter to return from the output window. F12 reopens the previous
output without executing the program again.

```text
pacman -R --noconfirm motd
pacman -R --noconfirm motd-data
```

Removal leaves the input archives in place. To run an isolated test
without using the inbox names or replacing an old resident client, run this command from PowerShell.

```powershell
pwsh -NoProfile -File tests/pacman_transaction_live.ps1 -Port COM4 -Sync
```

#### What the offline client accepts

- The repository is a single directory named `repo` under the selected
  root. The client recognizes `.pkg.tar` and `.pkg.tar.gz`. Other suffixes
  are ignored. Archive names must start with an ASCII letter or digit
  and use letters, digits, `_`, `.`, `+` or `-`, up to 63 bytes including
  the suffix. Links and nested repositories are unsupported.
- The client scans at most eight archives and requires one version per
  package name. All candidates must pass archive validation before the
  client lists or installs any of them. The guest keeps the checked
  payloads in memory. It never runs a host package manager.
- `-S --noconfirm NAME [NAME ...]` uses the names in `.PKGINFO`.
  For new packages the client prefers installed providers and resolves
  missing requirements from the directory. It rejects cycles, version
  conflicts and duplicate file ownership before writing. Give an
  [upgrade](#upgrading-by-name) its own command.
- The client acquires one local database lock for the entire install.
  It publishes success messages only after every package commits. If a
  write fails, it attempts to undo fresh installs in reverse order.
  Previously installed providers are left alone. RAMFS must have space
  for the archives, installed files, lock and database records. There is
  no remote index, `-Sy`, `-Syu` or signature verification.

### Previewing an installation

Use `-Sp` or `--sync --print` to see what the offline resolver would
install. With the three archives from the next example in `/ram/repo`,
start with none of them installed.

```text
pacman -Sp motd machine
pacman -Sp --print-format=%n-%v motd machine
```

The first command lists actual archive paths in installation order.
The second prints `motd-data-1.10-1`, `motd-1.0-1` and `machine-1.0-1`
on separate lines. The data package precedes its first consumer. Existing
providers that satisfy a dependency stay out of the plan. Add `--needed`
to omit explicitly requested packages with equal versions. An empty
plan produces no package lines and exits successfully.

| Format field | Output |
| --- | --- |
| `%l` | Full local archive path, the default |
| `%n` | Package name from the archive |
| `%v` | Version and release |
| `%r` | `offline` |
| `%s` | Archive size in bytes, compressed for gzip archives |
| `%%` | A literal percent sign |

Use a format of 1 to 127 printable ASCII bytes. For example,
`pacman -Sp --print-format "%n %v %s" motd` puts spaces between fields.
The board command must still fit in 63 characters. Use `-Si` for
unpacked payload sizes. The client rejects unknown fields, a trailing
percent sign and repeated formats. `--print-format` requires `-Sp`,
[`-Up`](#previewing-local-archives) or [`-Rp`](#previewing-a-removal).
Keep `--noconfirm` for actual installs. Mixing it with preview is an error.

Preview runs dependency resolution and transaction preparation before
printing any package. A missing target, an incompatible version or
conflicting paths fail the entire plan. A single named upgrade also
checks the old payload against its records. Preview takes no database
lock and leaves any existing lock alone. A concurrent writer can change
what the preview observes. The plan neither reserves space nor tests
write permissions. A later install repeats validation under its own lock.

### Installing several targets

With a fresh client and the `motd`, `motd-data` and `machine` archives in
`/ram/repo`, request both programs in one transaction. `motd` depends on the
text file in `motd-data`. The independent `machine` program calls `uname`.

```text
pacman -S --noconfirm motd machine
installed motd-data 1.10-1
installed motd 1.0-1
installed machine 1.0-1
Exit 0
pacman -Qkk motd motd-data machine
linux /ram/bin/motd
linux /ram/bin/machine -m
```

The guest reads each archive once under a single lock. It walks the
explicit names in command-line order, adding each missing dependency
before its first consumer. A dependency also named as a target installs
only once. Repeating a name explicitly, as in `motd motd`, fails.
If any target cannot be resolved the client leaves the installed tree alone.

Run `pacman -S --needed --noconfirm motd machine` to skip equal versions.
Without `--needed` every explicit name in a group must be new. Neither
mode can change a version in a group. Use a separate single-target
transaction to upgrade an installed provider. Sync saves one previous
package for an upgrade. Fresh packages can be undone in reverse order.

The repository holds up to eight packages including dependencies. The
[XilianOS argument parser](../kernel/app.c) accepts eight words including
`pacman`. This leaves room for up to five short names after `-S --noconfirm`
or four with `--needed`. The complete command must also fit in 63 characters.
The Linux comparison test can pass all eight names explicitly.

For a self-contained demonstration with the full kernel, attach to an
idle board with the default pacman configuration already staged. Close the
serial terminal before running the test from PowerShell.

```powershell
pwsh -NoProfile -File tests/pacman_transaction_live.ps1 -Port COM4 -Sync -Multi
```

This uses three private RAMFS trees. It rejects a missing second name
and a duplicate, installs both programs, repeats with `--needed` and
runs both installed ELF files. It checks all three payloads and cleans
up the test packages, archives and directories. It does not replace the
resident client or write to the SD card.

### Installation reasons

```text
pacman -Qe
pacman -Qd
pacman -Qdt
```

`-Qe` (`--query --explicit`) selects explicitly installed packages.
`-Qd` (`--query --deps`) selects packages marked as dependencies.
Combine `-d` with `-t` to find orphans. Add `-q` to print names alone.
For example, `-Qduq` lists packages marked as dependencies that have
an offline upgrade available. An empty selection exits with status 1.
These queries never remove anything.

On a fresh `-S motd` installation the default is to mark `motd` explicit
and `motd-data` as a dependency. While `motd` needs it, `-Qdt` excludes
`motd-data`. Removing `motd` leaves `motd-data` on the list until
another program needs it.
If both names appeared on the original command line, both count as
explicit regardless of resolution order. Fresh `-U` targets are explicit.
By default, upgrades preserve the existing reason. Packages skipped by
`--needed` always keep their reason.

For packages marked as dependencies, the local `desc` record stores
`%REASON%` with value `1` between the version and any dependency list.
An absent field means explicit, including for older records. There is
no reliable way to infer how old packages were installed. Use the current
client to read databases containing the new field. Reason filters validate
the entire installed set before printing, including for named queries.
A duplicate, misplaced or malformed reason fails the query.

### Setting the installation reason

Use one of the following commands for a fresh installation. Both need
`motd` and `motd-data` in the [offline repository](#offline-repository).

```text
pacman -S --asexplicit --noconfirm motd
pacman -S --asdeps --noconfirm motd
```

| Option | Effect on newly installed or upgraded packages | Fresh example |
|---|---|---|
| `--asexplicit` | Mark every addition explicit, including automatically selected providers. | `-Qe` includes both packages. |
| `--asdeps` | Mark every addition as a dependency, even a named target. | `-Qd` includes both. Only `motd` of this pair matches `-Qdt`. |

The same options work with `-U`. On upgrade, an override replaces the
old reason only if the transaction commits. A dependency already in
place and an equal version skipped by `--needed` both keep their reason.

The options must precede the targets. The port rejects combining the
two flags. It also rejects them with `-R`, `-T`, `-Q`, `-Sl`, `-Ss` or
`-Si`. A `-Sp` or `-Up` preview accepts one flag and leaves the database
unchanged. Reason flags do not bypass `--noconfirm` for a real install.

### Changing an installed package's reason

To keep a program even when nothing requires it, mark it explicit. To
let `-Qdt` find it when it has no dependents, mark it as a dependency.
For example, after installing the `machine` sample, try both settings.

```text
pacman -D --asdeps --noconfirm machine
pacman -Qdtq
pacman -D --asexplicit --noconfirm machine
pacman -Qeq machine
pacman -Qkk machine
```

`-D` (or `--database`) takes one installed package, one reason and
`--noconfirm`. It refuses the bootstrap package, unexpected directory
entries and missing or inconsistent fingerprint metadata. It does not
open the payload or need the archive. Use `-Qkk` to check installed data.

The port builds the upstream `database.c` frontend unchanged. Under
libalpm's transaction lock, the adapted `alpm_db_set_pkgreason` validates
`desc` and `files` even if the reason already matches. A change adds or
removes the `%REASON%` field in an exclusively created sibling `.reason`.
The client checks the staged bytes, the original record and file modes
before replacing `desc` with Linux i386 `rename` (38). The version,
dependencies, checksums, file list and installed programs stay intact.
Only one record is replaced. This operation has no persistence across
a RAMFS reset.

On a kernel without `rename`, requesting the existing reason succeeds.
A change reports `kernel lacks rename for database updates` and exits
with status 1. The client removes its own staging file and keeps `desc`.
It never overwrites a pre-existing `.reason`. If cleanup fails, inspect
the directory before retrying.

### Finding offline updates

The following queries take no transaction lock and never change the
installed packages. They accept exact package names after the options.
Omit names to scan all installed packages in name order. Add `-q` for
names alone. With explicit names the client preserves order and repeats.

| Query | Selection |
|---|---|
| `-Qu` or `--query --upgrades` | A same-name archive has a strictly newer version or package release. |
| `-Qm` or `--query --foreign` | The installed name has no archive in the offline directory. |
| `-Qt` or `--query --unrequired` | No installed package has a declared dependency satisfied by this package. |
| `-Qut` or `-Qmt` | Apply the unrequired filter to updates or foreign packages respectively. |

`-Qt` works without a repository and checks all installed dependency
records. It can include manually installed programs and the staged client.
Review the results before removing anything. A package absent from the
repository can still be required by another installed package.
`-Qu` and `-Qm` require a readable `repo` directory in the selected root
and its own `db/local`. An empty directory makes every installed package
foreign. A missing directory, duplicate package or malformed archive
makes the query fail before printing any package, even for named targets.

An empty result returns 1 with no diagnostic. An unknown target also
returns 1 and names the missing package on stderr. Other matching targets
still print. Do not combine `-m` with `-u` or `-e` with `-d`. These
filters and `-t` cannot be used with `-Qi`, `-Qo`, `-Ql`, `-Qk` or `-Qp`.

For example, the [upgrade test](#upgrading-a-local-package) puts two newer
archives in a private repository. The first query reports both upgrades.
The second shows just the application because it depends on the data.

```text
pacman -Qu
motd 1.0-1 -> 1.1-1
motd-data 1.10-1 -> 1.11-1
Exit 0
pacman -Qutq
motd
Exit 0
```

`-Qu` compares versions. The transaction checks whether each candidate
can be installed. In this example `motd 1.1-1` needs exactly
`motd-data=1.11-1`. Trying to upgrade the application first fails.
Both updates stay in the list.

### Offline system upgrade

To upgrade the [installed pair](#finding-offline-updates) together,
put the two new archives in `/ram/repo`, replacing the old candidates in
that directory. Keep the installed files and database in place.

```text
pacman -Sup --print-format=%n-%v
pacman -Su --noconfirm
pacman -Qkk motd-data motd
linux /ram/bin/motd -n
```

The first command prints `motd-data-1.11-1` followed by `motd-1.1-1`.
`-Sup` (also `--sync --sysupgrade --print`) reads the plan without
taking a writer lock. Without a format it prints the archive paths.
`-Su --noconfirm` takes one writer lock and computes its own plan again.
The upgraded program reads `news.txt` from the data package.

- Pass no target names. The client starts with installed packages with
  a strictly newer same-name archive. It then adds any required [new
  dependencies](#new-dependencies-during-upgrades) to the same transaction.
  An equal or older archive cannot replace an installed provider.
  `-Suu`, `--needed`, `--asdeps` and `--asexplicit` are rejected.
- The client checks the offline archives and installed `desc` metadata.
  If nothing is newer, preview prints nothing and commit reports
  `there is nothing to do`. Both exit with 0. Use `-Qkk` for an integrity
  check, including when the plan is empty.
- For a nonempty plan, the client checks dependencies against the
  proposed final versions, including every unchanged consumer. It
  rejects cycles, conflicting paths, transfers of ownership, damaged
  target files and existing destination records before removing anything.
  Existing packages retain their reasons. New providers count as dependencies.
- The client snapshots the packages being replaced, removes old versions
  in reverse plan order and installs providers before consumers. It prints success
  only after every install succeeds. If a step fails it tries to remove
  the new versions and restore all removed versions from memory. A second
  error can interrupt recovery. There is no journal or power-loss recovery.
- The eight-archive ceiling is independent of the board's shared 64 RAMFS
  nodes and 640 KiB data pool. Archives, directories, installed files,
  database entries and temporary files all use this space. A successful
  preview does not guarantee enough room to commit.

### New dependencies during upgrades

Suppose you have `motd 1.0-1` and `motd-data 1.10-1` installed. A new
release now keeps the news in a separate package. Place these three
archives from `scripts/pacman_demo.py --upgrade` in the offline repository,
one version per name.

| Package | Requires | Provides |
| --- | --- | --- |
| `motd 1.2-1` | `motd-data=1.12-1` | `bin/motd` |
| `motd-data 1.12-1` | `motd-news=1.0-1` | `bin/motd.txt` |
| `motd-news 1.0-1` | None | `bin/news.txt` |

`pacman -Qu` shows two updates. To see all three actions in dependency
order, run `pacman -Sup --print-format=%n-%v`. With the news archive
missing, both preview and commit refuse the plan. Once the full set is
available, the following commands apply it and verify the result.

```text
pacman -Su --noconfirm
pacman -Qd
pacman -Qo /ram/bin/news.txt
pacman -Qqkk
linux /ram/bin/motd -n
```

`-Qd` lists the data and news packages. The application stays explicit.
An already installed provider that meets the final requirements is reused.
Each newly selected package can introduce further dependencies. Shared
providers are installed once. Unrelated archives are left alone. An
unchanged package with a missing dependency cannot trigger an installation
by itself. File ownership cannot move between packages during a transaction.

### Upgrading by name

With the old pair installed and one newer archive per name in `/ram/repo`,
upgrade the provider first. The commands below run at the XilianOS prompt.

```text
pacman -S --needed --noconfirm motd-data
pacman -Qu
pacman -S --needed --noconfirm motd
pacman -Qu
pacman -Qkk motd-data motd
linux /ram/bin/motd -n
```

The first `-Qu` shows only `motd 1.0-1 -> 1.1-1`. The second prints
nothing and exits with 1. The upgraded application reads `news.txt`
from the data package. The client looks up the name in the validated
directory, so the archive filename can differ from the package name.

A named upgrade replaces at most one installed package. It can install
new dependencies recursively under the same lock. If a requirement would
force another installed package to change version, `-Sp` and `-S` reject
the plan. Upgrade the provider separately if that leaves the old consumer
working. Use [`-Su`](#offline-system-upgrade) for interdependent updates.
An archive supplied to `-U` never pulls packages from the repository.

For example, use the original pair with the three [split
archives](#new-dependencies-during-upgrades) in the repository. Preview
and apply only the data update.

```text
pacman -Sp --print-format=%n-%v motd-data
pacman -S --noconfirm motd-data
pacman -Qu
pacman -Qdq
pacman -Qqkk
```

The preview lists `motd-news-1.0-1` before `motd-data-1.12-1`. Both
are dependencies after the update and `-Qu` still lists `motd`. The
old application remains installed until you request it separately.
Use `pacman -S --noconfirm motd` to update it, then run
`linux /ram/bin/motd -n` to read the newly installed news file.

When you repeat a command with `--needed` and the versions match,
libalpm warns that it is skipping the package and
pacman exits with 0 after releasing the lock. This comparison uses the
version and release only. Use [`-Qkk`](#checking-installed-files) to
verify installed bytes and permissions. Without `--needed`, the same
version reports `already installed` and exits with 1. Downgrades are
always rejected. The flag is valid only for an explicit offline `-S`
transaction. A newer package still requires the normal integrity and
dependency checks. `-U` takes explicit archive paths.

### Checking local dependencies

This example packages the welcome text separately from the [Linux i386
program](../apps/tools/motd.c) that reads it. Start with the current client
in a clean session. The two transports create different archive files and
refuse to overwrite either name. Close the serial terminal before transfer.

```powershell
python -B scripts/pacman_demo.py --motd
pwsh -NoProfile -File scripts/run_elf.ps1 -Port COM4 -File build/pm_motd_data.elf -Arguments put
pwsh -NoProfile -File scripts/run_elf.ps1 -Port COM4 -File build/pm_motd_gzip.elf -Arguments put
pwsh -NoProfile -File scripts/boot.ps1 -Port COM4 -Attach
```

Run these commands in the XilianOS shell. Both archives stay in RAMFS
after removal. To test on an existing session without using these fixed
paths, see the isolated `-Dependencies` test below.

```text
pacman -T motd-data>=1.9
pacman -U --noconfirm /ram/local.pkg.tar
pacman -T motd-data>=1.9
pacman -U --noconfirm /ram/local.pkg.tar.gz
linux /ram/bin/motd
pacman -R --noconfirm motd
pacman -R --noconfirm motd-data
```

The first `-T` reports a missing dependency with status 127. Installing
`motd-data 1.10-1` makes the second check return 0 because libalpm compares
numeric version segments. The program opens the adjacent `motd.txt` file
and prints `Welcome to XilianOS, Cyrene!`. Installing the program alone
before its data returns 1. Removing the data while the program is
installed also returns 1.

Each `depend = NAME` line in `.PKGINFO` declares one required package.
A literal name can include a version constraint using `=`, `<`, `>`, `<=`
or `>=`, with no spaces. Examples include `depend = libfoo` and
`depend = motd-data>=1.9`. The release is optional in a requirement and
compared only when both versions specify it. Use up to eight distinct
names. Each name and version is limited to 23 bytes. Self dependencies,
duplicate names, epochs, library sonames, virtual providers and optional
dependencies are unsupported. Only a fresh `-S` installation selects
missing packages from the offline directory.

The local database stores the dependency list in `%DEPENDS%`. A mutation
validates the installed descriptions before changing package files.
Before removal, the client reads the dependency lists of other packages
and rejects the operation if it would take away their required provider.
This checks installed package records. File existence is checked separately
with `-Qk`. Use only a trusted database and packages.

### Previewing local archives

Use `-Up` or `--upgrade --print` to prepare an installation from explicit
paths. With both [welcome archives](#checking-local-dependencies) present
and neither installed, try the following at the XilianOS prompt.

```text
pacman -Up /ram/local.pkg.tar.gz /ram/local.pkg.tar
pacman -Up --print-format=%r/%n-%v /ram/local.pkg.tar
```

The first command prints `/ram/local.pkg.tar` before `/ram/local.pkg.tar.gz`
because the program needs the data. The second prints `local/motd-data-1.10-1`.
The [format fields](#previewing-an-installation) use the supplied path for
`%l`, including relative paths, `local` for `%r` and the stored file length
for `%s`. A gzip input reports compressed bytes. The default format is
`%l`. Empty paths and ASCII control characters are rejected.

If the board still has an older client, leave both archives in place,
close the terminal and use PowerShell to send the current client once.
This previews the same pair without replacing `/ram/bin/pacman`.

```powershell
python -B scripts/build_pacman.py
pwsh -NoProfile -File scripts/run_elf.ps1 -Port COM4 -File build/pacman.elf -Arguments "-Up /ram/local.pkg.tar.gz /ram/local.pkg.tar"
```

Use `-Qp` to inspect individual files. A `-Up` plan checks the whole set
against the installed database and destination paths before printing
any entry. Missing dependencies must be installed or supplied explicitly.
For an upgrade pass one newer archive. The client also verifies the old
files and checks packages that depend on them. Leave out `--needed` and
`--noconfirm`. A preview leaves existing locks alone and writes no files.
It reserves no space or paths. An install repeats the checks under lock
and can still fail if available storage or package state changes.

### Installing several local archives

With the [two welcome archives](#checking-local-dependencies) in RAMFS
and neither package installed, run these commands at the XilianOS prompt.

```text
pacman -U --noconfirm /ram/local.pkg.tar.gz /ram/local.pkg.tar
pacman -Qqkk
linux /ram/bin/motd
```

The gzip archive contains the program. Its dependency is in the second,
uncompressed archive. The client prints `installed motd-data 1.10-1`
before `installed motd 1.0-1`. The program reads its text file and prints
`Welcome to XilianOS, Cyrene!`. Both input archives remain available.

The client opens each named archive under one database lock. It resolves
requirements from the installed cache and the supplied packages only.
It never searches `repo/` for an omitted provider. Shared dependencies
are installed once. A duplicate package name, a version conflict, an
unsatisfied dependency, a cycle or a file collision blocks the group.
If writing a later package fails, the client attempts to roll back in
reverse order. Check the [transaction limits](#supported-format-and-safeguards)
and the database before retrying.

All packages in a group must be new. Pass a single path to
[upgrade an installed package](#upgrading-a-local-package). The client
accepts up to eight archives. The XilianOS shell can pass at most five
paths after `pacman -U --noconfirm` and the complete line must fit in
63 characters. The example above uses 62.

### Previewing a removal

Run `-Rp` or `--remove --print` against the installed database. For the
welcome example, try these commands while both packages are installed.

```text
pacman -Rp motd-data motd
pacman -Rp --print-format=%r/%n:%s motd
```

The first command lists `motd-1.0-1` followed by `motd-data-1.10-1`.
Since the program depends on the data, it must be removed first.
Asking for `pacman -Rp motd-data` alone fails with a dependency error
while `motd` still needs it. The second command prints `local/motd:` followed by the
size in bytes of the installed program.

The [print fields](#previewing-an-installation) have three differences
for installed packages. The default `%l` is `NAME-VERSION` including the
release. `%r` is `local` and `%s` sums the verified payload bytes across
all installed members. It excludes metadata and archive compression.
The preview works without a repository or the original archive.

The client checks the whole group before printing any names. It reads
installed files and records, leaves the database lock alone and skips
the temporary mode probe. The plan can change if a writer is active.
Actual removal repeats validation under its own lock and can still fail.
The port rejects `--noconfirm` with a preview and
rejects `--print-format` without a preview.

### Removing unneeded dependencies

Suppose `pacman -S --noconfirm motd` installed `motd-data` automatically.
To see which packages would go away with the program, run

```text
pacman -Rsp motd
```

With no other consumers, the plan lists `motd-1.0-1` then
`motd-data-1.10-1`. If you installed the data explicitly or another program
still needs it, the plan lists only `motd`. After reviewing it, run

```text
pacman -Rs --noconfirm motd
```

`--remove --recursive` is the long form. The transaction follows the
selected programs' dependency chains. It adds a provider only when its
reason is dependency and every installed consumer of that version is
already selected. Naming two programs can therefore release a shared
dependency. Unrelated orphans stay installed. Naming an explicit package
directly still requests its removal. A consumer outside the transaction
that needs a named package blocks the operation.

Both preview and commit check the entire expanded group, with the same
eight-package limit including dependencies. An over-limit request fails
before removing anything. A preview needs no lock. A real transaction
takes one lock and recomputes the plan. Review it again if the installed
set changed. `-Rss`, `-R --search` and `-S --recursive` are rejected.

### Removing several packages

With `motd` and `motd-data` installed, you can remove the program and
its data in a single transaction. At the XilianOS prompt, run

```text
pacman -R --noconfirm motd-data motd
```

The client removes `motd` before `motd-data` even though the data appeared
first on the command line. Removing `motd` alone keeps its data. If any
package outside the group still needs a selected provider, the whole
request fails. Missing or duplicate names, dependency cycles and changed
or shared files also block removal.

Under one database lock, the client snapshots each selected payload
and verifies both local records against it. It removes the first eligible
name in argument order. A provider becomes eligible only after all its
consumers are gone. Success lines are printed only after the last removal.
If an operation fails, the client tries to repair the current package and
restore earlier packages in reverse removal order. See the rollback limits
below before retrying a failed transaction.

The client accepts up to eight distinct names and needs up to 96 KiB of
payload memory per package plus metadata. The XilianOS shell allows up to
five short names after `pacman -R --noconfirm`. Extra options reduce the
available space. The complete command must fit in 63 characters.

### Upgrading a local package

Point `-U --noconfirm` at an archive whose name matches an installed package
and whose version is newer according to libalpm. Transfer the archive under
an unused input name. The client leaves the input intact. For example,
start with the current resident client, no installed `motd-data` and both
input names free. Close the terminal and send the two data archives.

```powershell
python -B scripts/pacman_demo.py --upgrade
pwsh -NoProfile -File scripts/run_elf.ps1 -Port COM4 -File build/pm_motd_data.elf -Arguments put
pwsh -NoProfile -File scripts/run_elf.ps1 -Port COM4 -File build/pm_data_next_gzip.elf -Arguments put
pwsh -NoProfile -File scripts/boot.ps1 -Port COM4 -Attach
```

In the board shell, compare the installed version and file list before
and after the second `-U`. Only `1.11-1` contains `bin/news.txt`.

```text
pacman -U --noconfirm /ram/local.pkg.tar
pacman -Q motd-data
pacman -Ql motd-data
pacman -U --noconfirm /ram/local.pkg.tar.gz
pacman -Q motd-data
pacman -Ql motd-data
pacman -Qk motd-data
cat /ram/bin/news.txt
pacman -R --noconfirm motd-data
```

To try both sides of a version constraint, close the terminal and run the
following from the repository root. It requires the default `[options]`
configuration and an idle shell or HD Files home. The test uses five
fresh RAMFS directories. It sends the client over UART for each transaction,
so a resident query-only client can remain in place.

```powershell
# Upgrade from the archive paths.
pwsh -NoProfile -File tests/pacman_transaction_live.ps1 -Port COM4 -Upgrade
# Repeat in another fresh tree, this time by repository name.
pwsh -NoProfile -File tests/pacman_transaction_live.ps1 -Port COM4 -Upgrade -ByName
```

The test installs `motd 1.0-1` and `motd-data 1.10-1`. It builds an
offline directory from copies of the newer archives, checks `-Qt`, `-Qm`,
`-Qu` and `-Qutq` and checks for a leftover database lock. The new `motd`
requires exactly `motd-data=1.11-1`, so upgrading the program first fails.
Both updates remain visible after the rejection. `-ByName` uses `-S`
for both upgrades and then repeats them, checking that only `--needed`
accepts an equal version. In this mode the initial `-S` names just `motd`.
The test checks that `-Qduq` finds the pending data update and `-Qd` still
lists the data after upgrading it by name. Without `-ByName` both initial
packages are installed explicitly with `-U`. Both modes use `-U` for the
final incompatible archive tests.
After upgrading the data and then the program, `motd -n` reads a newly
installed `news.txt`. The test tries an incompatible data upgrade and a
program downgrade, checks that the installed pair still works, verifies
each payload against the plain archive and removes the temporary packages.

Each upgrade holds the database lock while it checks both manifests,
the installed files and their owners. The replacement may add, drop or
retain paths. Only files owned exclusively by the old version may be
replaced. The client checks the new requirements, walks their installed
dependencies to prevent a cycle through the target, and rejects changes
that would break another package's satisfied requirement. Install needed
dependencies first. To upgrade several installed packages in one
transaction, use [`-Su`](#offline-system-upgrade).

### Supported format and safeguards

- The [archive reader](../ports/pacman/archive_port.c) accepts POSIX ustar
  or one gzip member containing it. Both the input and the expanded tar
  must fit in 128 KiB. The client checks the header, optional header CRC,
  end of the DEFLATE stream, expanded size and CRC32. It rejects trailing
  data and concatenated gzip members. CRC32 does not prove authenticity.
- Include one `.PKGINFO` up to 2048 bytes, an optional `bin/` directory
  and one to eight distinct, nonempty `bin/NAME` regular files with modes
  0755 or 0644. The combined payload limit is 96 KiB. An optional `size`
  field must equal the total payload bytes. Use `pkgname = machine`, `pkgver = 1.0-1`
  and `arch = i386` or `arch = any`. Names start with an ASCII letter or
  digit and can also contain `_`, `.`, `+` and `-`. The version has one
  hyphen before a numeric release. Name and version are each limited to
  23 bytes, and the relative payload path to 31 bytes. The optional
  `pkgdesc` field may occur once. After trimming surrounding spaces and
  tabs, it must contain 1 to 127 printable ASCII bytes. The client rejects
  malformed metadata even if a search would exclude the package.
- All writes require `--noconfirm`. `-D` changes one tracked package's
  installation reason. `-Su` replaces newer matches in a single offline
  transaction. A fresh `-S` install accepts several
  targets and can skip equal versions with `--needed`. `-R` accepts one
  or more names. `-U` accepts several fresh packages together or one
  strictly newer replacement. A reinstall or downgrade
  reports `duplicate target`. Install scripts, links and unmanaged file
  collisions are refused. The `pacman` package and
  `bin/pacman` path are reserved. Running an installed program requires a
  compatible static i386 Linux ELF. Use its explicit path with `linux`.
- For transactions, the root must already contain `bin/` and `db/local/`.
  On the board use `/ram/` or a private subdirectory of it. The WSL tests
  use private `/tmp/` trees. For a write, the client creates `db/db.lck` exclusively.
  It checks every destination before writing, reads each new file back,
  then verifies the database records. On failure it cleans up the files
  it created. Before an upgrade or removal it also creates and unlinks an
  empty `bin/.pm-mode` exclusively to verify that a 0755 file can be restored.
  A collision or a restrictive Linux umask that strips these bits stops
  the transaction before any installed files are removed.
- Before removal or upgrade, the client snapshots all members and checks
  both database records, ownership conflicts, sizes, modes and FNV-1a change detectors.
  The original single-file `%XOSFILE%` record relies on the trusted file
  list for its path. Multi-file `%XOSFILES%` binds each entry to its path.
  These checks cannot authenticate packages. Each previous or incoming
  package has its own payload buffer of up to 96 KiB. If a later unlink
  or replacement write fails, the client tries to restore removed files
  and both original database records. Inode numbers and timestamps may change.
  An incomplete rollback reports `transaction aborted`. Preserve the tree
  for inspection if that happens. There is no crash journal.

## Query semantics

- Use options before targets. Short options can be combined. The long forms
  `--query`, `--search`, `--file`, `--quiet`, `--list`, `--check`, `--owns`, `--info`,
  `--explicit`, `--deps`, `--unrequired`, `--foreign`, `--upgrades`,
  `--config`, `--dbpath` and `--root` are available. The i386 port
  accepts exact names and does not permute argv.
- The default root is `/ram/`, the default database is `/ram/db/` and the
  configuration is `/ram/pm.conf`. The one supported section is `[options]`
  with an optional `DBPath` directive. An explicit `-b` overrides it. With
  `-r` and no database override, the database defaults to `ROOT/db/`.
  Mutations require this layout even with an explicit override. Use absolute paths.
- `-T` or `--deptest` tests the named requirements against the local package
  cache. It prints only unsatisfied requirements in argument order and
  returns 127 if any are missing, or 0 when all match. Invalid syntax and
  database scan failures return 1. This operation takes no transaction lock.
- `pacman -Qo /ram/bin/motd` reports the installed package and version
  that own the file. `-Qoq` prints only the name. Supply one or more
  existing regular files as absolute paths under the selected root.
  The command rejects links, directories, empty components, `.` and `..`.
  It uses complete paths and never searches the host's PATH. Each file
  list must be a single `%FILES%` record with up to eight distinct
  relative paths of at most 31 bytes each. A duplicate owner for a
  requested file, an unreadable list or an unowned target fails the
  query. Ownership comes from the database, independent of file contents.
- `pacman -Qi motd-data` displays the installed name and version, its
  direct `Depends On` entries and the packages that directly require
  this version (`Required By`). Omit names for all installed packages.
  Before printing any record, the guest checks the dependency data for
  the whole local cache. A missing or incompatible provider leaves the
  requirement visible in the consumer's record but adds no reverse edge.
  This view is independent of `-Si`, which reads the repository archives.
- Both `-Qo` and `-Qi` preserve target order. A bad target returns status
  1, while other valid targets still print. The commands do not acquire
  a transaction lock, modify the package database or consult `/ram/repo`.
  They are separate queries and cannot be combined with `-Ql` or `-Qk`.
- `pacman -Qk machine` checks for the existence of each recorded path under
  the chosen root and prints a summary. `pacman -Qqk` lists only missing
  paths with the package name. A missing file makes the query return 1.
  These checks do not compare bytes, permissions or timestamps. A modified
  file can pass `-Qk` and still block removal.
- The 3.5 local backend obtains names and versions from package directories
  and reads the `%FILES%` section on demand. Listing installed paths reports
  database metadata. It does not check each file's existence or integrity.
  Duplicate names, overlong records and I/O errors cause query failure.
  The local database omits licenses and build dates. Repository sections
  and Include directives are unsupported.

### Searching installed packages

After installing the `machine` demo, run

```text
pacman -Qs uname
```

The description contains the search term, even though the package name
does not. The guest prints

```text
local/machine 1.0-1
    Query the Linux uname system call
```

Use `-Qsq` for names alone. With no terms, `-Qs` lists all installed
packages in name order. Each term must occur in either the package name
or the description. For example, `pacman --query --search MACH linux`
matches `machine` across the two fields. Matching uses the same
case-insensitive ASCII substring rules as `-Ss`. Punctuation is literal.
File names, versions and dependency strings are outside the search.

`-Qs` reads installed records even if the archive has been removed or
the repository contains a newer version. It neither opens `repo/` nor
takes a transaction lock. Use `-Ss` to search that repository. Search
cannot be combined with other local query modes or filters. No matches
means no output and exit status 1. An invalid term or unreadable package
record reports an error on stderr. The guest checks the entire local
catalog before printing any match.

When a package includes `pkgdesc`, installation saves it in an optional
`%DESC%` field after the version and optional install reason, before the
dependencies. It holds one line of 1 to 127 printable ASCII bytes. A
successful upgrade replaces this text or clears it if omitted. Failed
transactions restore the previous description with the payload. Old
records and the bootstrap still work. Without a description the name
remains searchable and the second line shows `None`. The placeholder
does not match search terms.

Use the same current client for all operations on a given database.
Older clients reject the new field during strict metadata checks.
The live tests use a private root and leave the resident client and its
database alone.

### Checking installed files

This port extends the single `-k` flag in pacman 3.5.4. Use `-Qkk`
or `--query --check --check` for a read-only comparison against local
installation records. With no names it scans all installed packages,
including the freshly staged client. To narrow the check, supply one
or more package names. In the offline demo a clean check looks like this.

```text
pacman -Qkk motd motd-data
motd: 1 total file, 0 altered files
motd-data: 1 total file, 0 altered files
Exit 0
```

The client checks each path, regular file type, single link, permission
bits, size and 32-bit FNV-1a checksum. It streams 512 bytes at a time,
checks the opened descriptor and requires EOF after the last byte.
A timestamp change alone is ignored. A missing file counts as altered.
`-Qqkk` prints only the package name and path of each affected file.
Errors reading metadata still go to stderr. Any failed check returns 1.
The query takes no lock, performs no repairs and needs no repository.
Use an idle, trusted tree. The checksum detects ordinary changes and
cannot authenticate a package or its database.

The [database reader](../ports/pacman/dbops.h) checks the exact
`%FILES%` record before using the sizes, modes and checksums. A single-file
`%XOSFILE%` record takes its one path from that list. The `%XOSFILES%`
format also stores the paths and requires an exact match in order.
The [bootstrap](../ports/pacman/bootstrap.c) writes a separate `%XOSBOOT%`
record restricted to `pacman 3.5.4-1` with no dependencies, `bin/pacman` at
0755 and `pm.conf` at 0644. Its ELF must fit within the 3 MiB loader limit
and available RAMFS space. Ordinary packages have a 96 KiB aggregate
payload limit. Older records without fingerprints report
`no file fingerprints` and status 1 on a full check. You can still use
`-Qk` on those packages or `-Qkk` on a named package with records.

## Reproduce the port

Use Python 3.9+, PowerShell 7.2+, Clang, LLD (or the Windows Rust toolchain's
rust-lld) and an ELF-capable GNU objdump. Only the initial source fetch needs
network access. For offline use cache both `build/pacman-3.5.4.tar.gz` and
`build/tinf-1.2.1.tar.gz`. The builder's `--archive PATH` option changes
the location of the pacman source archive only.

The [tinf preparation step](../scripts/prepare_tinf.py) fetches Joergen
Ibsen's [tinf 1.2.1](https://github.com/jibsen/tinf/tree/9929246b87f0946b124cfa2a89894b8943b0b072)
from its pinned GitHub commit. The tarball must be 30,374 bytes with SHA-256
`7bd54db053e9cd9290cd28a6a4250ea8d4cc3f2e2598da29387e4ea2b956f2e3`.
Each build copies the required files and zlib license to a private
`build/obj_tinf_*/` directory. The generated C replaces hosted assertions
with runtime checks, makes length comparisons explicit and requires the
decoder to consume all compressed bytes. Copyright notices remain intact.

```powershell
python -B scripts/build_pacman.py
pwsh -NoProfile -File scripts/stage_pacman.ps1 -BuildOnly
pwsh -NoProfile -File scripts/build_app.ps1 -LinuxAbi -Source tests/pacman_fixture.c -Output build/pm_fixture.elf
```

The [build](../scripts/build_pacman.py) creates `build/pacman.elf`.
`-BuildOnly` additionally produces `build/pacman_bootstrap.elf` without
opening the serial port. The build keeps generated C and a disassembly under
`build/obj_pacman_*/`. The [frontend](../ports/pacman/frontend_port.py) and
[backend](../ports/pacman/alpm_port.py) select code ranges from digest-checked
upstream files and emit explicit local changes in that directory. This preserves
the original source tree and copyright headers.

The selected code retains upstream main, argument and config parsing, query
dispatch and display, libalpm initialization, local directory scan, hash table,
cache lookup, sorting and file-list handling. The port removes unsupported
operations and adds bounded parsing and error propagation. It uses integer
arithmetic for the hash load threshold. The build switches six translation
units, including `database.c`, to `-O0` to avoid BT and BSF on the compact core and checks the linked
disassembly. The [POSIX layer](../ports/pacman/posix.c) uses Linux i386
stat64, fstat64 and getdents64 records. It supports F_OK existence checks
and absolute paths in XilianOS's namespace without symlinks.

The port keeps the `deptest.c` reporting loop, the literal-package path of
`deps.c` (`alpm_find_satisfier`, `_alpm_splitdep` and `_alpm_depcmp`) and the
comparison algorithm from `version.c`. The [source selections](../ports/pacman/alpm_port.py)
guard allocation failures and avoid subtracting a null operator pointer
when a dependency has no version. The [local database port](../ports/pacman/dbops_port.py)
uses the upstream section delimiters and a bounded list of validated
dependency strings. Existing dependency-free records keep their format.

The [repository adapter](../ports/pacman/repository.c) creates a libalpm
package cache from a fully validated offline directory for `-Qu` and `-Qm`.
The query frontend keeps `is_foreign` from upstream `query.c`. The port
also includes `alpm_sync_newversion` from libalpm's `sync.c`. It compares
each installed version once before displaying any updates. This port
adds the `old -> new` display and reuses the installed dependency graph
for `-Qt`. The installed snapshot also supplies the reason to upstream
`alpm_pkg_get_reason` and the `-Qd` and `-Qe` filters from `query.c`.
The upstream `be_local.c` writer emits the dependency marker and the port
checks the resulting bytes. No server or remote index is registered.

For an installed target `-S` submits only the matched archive to
`alpm_add_pkg` under the transaction lock. The [transaction port](../ports/pacman/trans_port.py)
keeps libalpm's version comparison and `PM_TRANS_FLAG_NEEDED` branch
from `add.c`. The [frontend](../ports/pacman/frontend_port.py) uses the
upstream option parser and the empty transaction exit in `sync.c`.
A comparison error fails the transaction before it can be treated as
an equal version. Named replacements borrow candidates from the same
kind of sync cache as `-Su`. Only the requested replacement seeds the
graph. Both paths use the same dependency, snapshot and rollback code.
Reason overrides apply to the incoming records, leaving the snapshots
intact. Explicit archive upgrades keep the separate `-U` path.

For `-Su` the [libalpm source selection](../ports/pacman/alpm_port.py)
keeps the same-name branch of `alpm_sync_sysupgrade` in upstream `sync.c`.
It walks the local cache and compares versions against a single validated
offline database. The port omits downgrade, ignore and replacement rules.
The [repository adapter](../ports/pacman/repository.c) lends candidate
objects to the transaction. The sync cache retains ownership of those
objects. The [local transaction adapter](../ports/pacman/transaction.c)
checks each incoming package against the proposed final versions using
`alpm_find_satisfier`. Missing names are looked up in the same cache.
The adapter appends only required providers, orders the resulting graph
and tracks which entries have old snapshots. If an install fails, it
removes the new entries in reverse order and restores only the snapshots.
This differs from a full Arch repository resolver.

The [i386 POSIX adapter](../ports/pacman/posix.c) uses syscall 33 for
libalpm's `access` checks. On an older kernel, only `ENOSYS` for `F_OK`
falls back to `stat64`. Permission errors propagate unchanged.

The [local query adapter](../ports/pacman/local_query.c) validates the
full path and checks every candidate's libalpm file list against the
stored record. It uses `alpm_find_satisfier` to compute reverse dependencies
in name order once per information query. The port retains the upstream
`query.c` ownership output and `package.c` information labels. A malformed
package directory or a symlink in place of one fails the cache scan.

For archive queries the port keeps the upstream `query.c` target loop,
`alpm_pkg_load`, package display and `alpm_pkg_free`. File and repository
queries share the display code for archive metadata. Only repository
queries include a repository name. The [loader](../ports/pacman/transaction.c)
releases the payload before freeing each queried package so an allocator
can reuse its address without exposing stale metadata.

For `-Sp` and `-Up` the port retains the upstream `sync_trans` and
`pacman_upgrade` print branches, `print_packages` iteration and
`PM_TRANS_FLAG_NOLOCK`. The archive loader copies the original path and
gets the stored length from the same file descriptor it reads. This keeps
both fields attached to the right package after dependency ordering. The port
substitutes local archive paths and a single-pass format renderer for
download URLs and repeated string replacement. The transaction cannot
enter commit with this flag. Its initialization failure paths and release
only remove locks acquired by the same transaction.

The [transaction selection](../ports/pacman/trans_port.py) retains the
upstream lock, initialization, target lists, `alpm_add_pkg` version
comparison via `_alpm_pkg_compare_versions`, prepare, commit and release.
The [frontend selection](../ports/pacman/frontend_port.py) keeps the
`sync.c` listing, search output, installed markers, named information
lookup and `sync_trans` control flow. The port selects `package.c` fields
available in the guest and displays exact bytes. The local frontend
retains `query_search` dispatch, name and version formatting, quiet mode
and iteration from upstream `query.c`. For `-Qs`, the
[local adapter](../ports/pacman/local_query.c) validates records and builds
a separate list of matches borrowing libalpm's cached packages. Both
search modes use a shared literal matcher in place of the upstream regular
expression engine. The selected `be_local.c` writer stores the description
from the transaction snapshot so rollback uses the original bytes. The
[offline resolver](../ports/pacman/repository.c) uses `alpm_pkg_load`,
`alpm_find_satisfier` and `alpm_add_pkg` to build a dependency-first target
list from the directory. All explicit names share one graph and scan.
For `-U` the port keeps the upstream `pacman_upgrade` load and add loop.
After all archives are loaded, the same dependency traversal orders
the existing `alpm_trans_get_add()` entries. The port publishes this
order only after validating the entire graph. It preserves ownership
of the package objects and uses the existing prepare and commit paths.
Installed versions in a group must match exactly under the libalpm
comparison and require `--needed`. The client resolves fresh targets before
asking libalpm to process those skips. The [local adapter](../ports/pacman/transaction.c)
checks all target paths and implements installation, upgrade, removal
and rollback. The [transaction port](../ports/pacman/trans_port.py)
selects the reason override from upstream `add.c`. It runs just before
writing each incoming package, after dependency selection and any reason
inherited from an older version. Rollback retains the original snapshot.
For `-Rs` the [libalpm adapter](../ports/pacman/alpm_port.py) compiles
`can_remove_package` and `_alpm_recursedeps` from 3.5.4 `deps.c`.
The [local queries](../ports/pacman/local_query.c) supply the same
version-checked dependency edges and installation reasons used by `-Qi`.
The expanded list borrows local package pointers and checks every append.
The [frontend](../ports/pacman/frontend_port.py) separates the long names
`--recursive` and `--search` even though both use the short option `-s`.

For grouped removal, the upstream `remove.c` target loop
populates the transaction. The adapter uses `alpm_find_satisfier` against
the installed cache to order removals and detect external consumers.
The port publishes that order through `alpm_trans_get_remove()`. The
upstream `pacman_remove` print branch calls `print_packages` and jumps
directly to transaction release. All three previews validate the root
before initialization because they skip the ordinary lock check.
This build omits remote sync databases and libarchive.
The [database adapter](../ports/pacman/dbops_port.py)
selects the 3.5.4 database directory and record writers. The
[record checks](../ports/pacman/dbops.h) restrict deletion to the two
verified records. The host never runs an installation on behalf of the FPGA.

## Tests

Use WSL Ubuntu with i386 support and Python 3 for the Linux comparison.
The offline kernel tests require Unicorn and a full `build/XilianOS.bin`.
Run the [port build commands](#reproduce-the-port) first to produce the
client, bootstrap and query fixture.

```powershell
python -B scripts/pacman_demo.py
python -B scripts/pacman_demo.py --tools
python -B scripts/pacman_demo.py --upgrade
python -B scripts/pacman_demo.py --chmod
wsl.exe -d Ubuntu --cd (Get-Location).Path --exec python3 -B tests/chmod_wsl.py build/chmod_tool.elf -v
python -B tests/pacman_chmod.py
python -B scripts/pacman_demo.py --archive build/machine-1.0-1-i386.pkg.tar
python -B tests/prepare_tinf.py -v
python -B tests/pacman_archive.py
python -B tests/pacman_rollback.py
python -B tests/pacman_upgrade_rollback.py
wsl.exe -d Ubuntu --cd (Get-Location).Path --exec python3 -B tests/pacman_wsl.py -v
wsl.exe -d Ubuntu --cd (Get-Location).Path --exec python3 -B tests/pacman_dbops_wsl.py -v
wsl.exe -d Ubuntu --cd (Get-Location).Path --exec python3 -B tests/pacman_deps_wsl.py -v
wsl.exe -d Ubuntu --cd (Get-Location).Path --exec python3 -B tests/pacman_deps_max_wsl.py -v
wsl.exe -d Ubuntu --cd (Get-Location).Path --exec python3 -B tests/pacman_upgrade_wsl.py -v
wsl.exe -d Ubuntu --cd (Get-Location).Path --exec python3 -B tests/pacman_sync_wsl.py -v
wsl.exe -d Ubuntu --cd (Get-Location).Path --exec python3 -B tests/pacman_multi_sync_wsl.py -v
wsl.exe -d Ubuntu --cd (Get-Location).Path --exec python3 -B tests/pacman_multi_upgrade_wsl.py -v
wsl.exe -d Ubuntu --cd (Get-Location).Path --exec python3 -B tests/pacman_multi_remove_wsl.py -v
wsl.exe -d Ubuntu --cd (Get-Location).Path --exec python3 -B tests/pacman_recurse_wsl.py -v
wsl.exe -d Ubuntu --cd (Get-Location).Path --exec python3 -B tests/pacman_archive_query_wsl.py -v
wsl.exe -d Ubuntu --cd (Get-Location).Path --exec python3 -B tests/pacman_print_wsl.py -v
wsl.exe -d Ubuntu --cd (Get-Location).Path --exec python3 -B tests/pacman_reason_wsl.py -v
wsl.exe -d Ubuntu --cd (Get-Location).Path --exec python3 -B tests/pacman_reason_flags_wsl.py -v
wsl.exe -d Ubuntu --cd (Get-Location).Path --exec python3 -B tests/pacman_database_wsl.py -v
wsl.exe -d Ubuntu --cd (Get-Location).Path --exec python3 -B tests/pacman_search_wsl.py -v
wsl.exe -d Ubuntu --cd (Get-Location).Path --exec python3 -B tests/pacman_local_search_wsl.py -v
wsl.exe -d Ubuntu --cd (Get-Location).Path --exec python3 -B tests/pacman_local_query_wsl.py -v
wsl.exe -d Ubuntu --cd (Get-Location).Path --exec python3 -B tests/pacman_check_wsl.py -v
wsl.exe -d Ubuntu --cd (Get-Location).Path --exec python3 -B tests/pacman_updates_wsl.py -v
wsl.exe -d Ubuntu --cd (Get-Location).Path --exec python3 -B tests/pacman_named_upgrade_wsl.py -v
wsl.exe -d Ubuntu --cd (Get-Location).Path --exec python3 -B tests/pacman_sysupgrade_wsl.py -v
pwsh -NoProfile -File scripts/build.ps1 -Pack
python -B tests/pacman_query.py
python -B tests/pacman_stage.py
python -B tests/pacman_transaction.py
python -B tests/pacman_tools.py
python -B tests/pacman_deps.py
python -B tests/pacman_upgrade.py
python -B tests/pacman_upgrade.py --named
python -B tests/pacman_upgrade.py --named --asdeps
python -B tests/pacman_upgrade.py --named --sysupgrade
python -B tests/pacman_upgrade.py --named --sysupgrade --desktop
python -B tests/pacman_autodeps.py
python -B tests/pacman_sync.py
python -B tests/pacman_multi_sync.py
python -B tests/pacman_recurse.py build/XilianOS.bin
python -B tests/pacman_database.py build/XilianOS.bin
pwsh -NoProfile -File tests/pacman_live.ps1 -Port COM4
# With the trusted bootstrap already installed
pwsh -NoProfile -File tests/pacman_live.ps1 -Port COM4 -Resident
pwsh -NoProfile -File tests/pacman_live.ps1 -Port COM4 -Resident -UartClient
pwsh -NoProfile -File tests/pacman_transaction_live.ps1 -Port COM4
pwsh -NoProfile -File tests/pacman_transaction_live.ps1 -Port COM4 -Gzip
pwsh -NoProfile -File tests/pacman_transaction_live.ps1 -Port COM4 -Tools -Gzip
pwsh -NoProfile -File tests/pacman_transaction_live.ps1 -Port COM4 -Dependencies
pwsh -NoProfile -File tests/pacman_transaction_live.ps1 -Port COM4 -Upgrade
pwsh -NoProfile -File tests/pacman_transaction_live.ps1 -Port COM4 -Upgrade -ByName
pwsh -NoProfile -File tests/pacman_transaction_live.ps1 -Port COM4 -Sync
pwsh -NoProfile -File tests/pacman_transaction_live.ps1 -Port COM4 -Sync -Multi
pwsh -NoProfile -File tests/pacman_transaction_live.ps1 -Port COM4 -Sync -Multi -GroupRemove
pwsh -NoProfile -File tests/pacman_transaction_live.ps1 -Port COM4 -Sync -Multi -GroupRemove -Recursive
pwsh -NoProfile -File tests/pacman_transaction_live.ps1 -Port COM4 -Database
pwsh -NoProfile -File tests/pacman_transaction_live.ps1 -Port COM4 -SelfCheck
```

The `-Resident` check uses the shell command and absolute ELF path with
no transfer. The default live test sends the same verified ELF for each query. A separate guest
creates two local databases below a fresh random RAMFS path. The test checks
sorting, quiet and named queries, file lists, missing paths under a private
root, an absent package, the dbpath
override and collision refusal. It checks the fixture contents before cleanup
and restores the initial idle shell or HD home view. It never installs the
bootstrap or deletes an existing user database. The offline staging test
also forces node exhaustion late in the bootstrap and checks rollback.

The [live transaction test](../tests/pacman_transaction_live.ps1) needs an
idle shell or HD Files home and the default `[options]` config. Each
ordinary query or transaction transfers the newly built client.
A random exclusive RAMFS root
keeps the test package, executable and database separate from the existing
session. Use `-Gzip` to exercise decompression. Both variants check duplicate
refusal, fresh queries, exact installed bytes, `-Qk`, `-Qqk`, execution of the
installed uname program, removal and empty directories. It restores
the starting view. The [kernel test](../tests/pacman_transaction.py) also
exercises the resident command, metadata allocation failure, a busy database
directory, corrupt gzip data and a modified payload. Neither test updates boot media.

`-Database` requires a kernel with `rename`. It checks both reason
changes, an existing reason, a staging collision and the original
program. Only for a known older kernel, add `-LegacyRename` to require
the specific refusal, original reason, cleaned staging file and working
program. This negative test cannot establish support for a change.
The [i386 replay](../tests/pacman_database.py) uses `--legacy` for the
same negative test. With a new kernel the emulator also reserves all
but one RAMFS node for a lock, checks that a failed update preserves the
old reason, then frees one node and retries. [WSL tests](../tests/pacman_database_wsl.py) also
watch database events and force short writes in isolated directories.

`-Tools` uses the four-file package. The live test runs every installed
program and compares the archive length with the output of the new `wc`.
The [kernel bundle test](../tests/pacman_tools.py) additionally exhausts
RAMFS nodes at two different installation steps, tests XPM coexistence
and checks refusal to remove modified or missing members. The separate
[WSL rollback test](../tests/pacman_rollback.py) relinks an isolated client
with a test-only unlink fault on the third payload. Held file descriptors
confirm which files disappeared. The test compares restored contents and
permissions and uses the regular client to remove the recovered package.
The grouped variant first unlinks two dependent packages. It requires
their payloads and both sets of records to be restored too.
A second test client fails the transaction allocation inside libalpm.
For both install and removal, a preview must leave the existing lock
inode and contents intact. A writer must release its own lock. All four
commands must report the allocation error on standard error and leave
standard output empty.

`-Dependencies` uses two exclusive temporary RAMFS directories on the board.
It verifies missing, satisfied and too-new requirements, the two refusal
paths, installed bytes, program output and cleanup. The [kernel test](../tests/pacman_deps.py)
also replaces the text inside its emulated RAMFS to demonstrate that the
program reads the installed file. WSL tests cover multi-level removal
guards, malformed records and an eight-dependency, eight-file package.

The [kernel upgrade test](../tests/pacman_upgrade.py) uses the resident
client and exercises rollback with the old database directory held busy.
Run it with `--named` to check the same failure through `-S`.
Add `--asdeps` to mark the program as a dependency during the named
upgrade. The earlier rejected upgrade must leave it explicit. To repeat
that check in private RAMFS trees on an idle board, run
`pwsh -NoProfile -File tests/pacman_transaction_live.ps1 -Port COM4 -Upgrade -ByName -AsDeps`.

The [offline system upgrade tests](../tests/pacman_sysupgrade_wsl.py)
run the production i386 ELF on WSL. They test exact version pins, ordering
through unchanged providers and an eight-package catalog. Two file size
limits induce short writes in the second package's payload and its local
database record. Open descriptors and directory events prove the first
package was replaced before rollback. The tests compare the restored tree
and retry without the limit. The i386 kernel replay holds the old data
record directory busy to check recovery after removing the consumer.
With `--desktop` it pins `motd` ahead of Notes and runs it from Favorites
before rollback, after recovery and after the upgrade. It compares all
three captured menu and output frames and checks that uninstalling the
program removes it from both Favorites and Recent.

On an idle board with the [live test prerequisites](#tests), run
`pwsh -NoProfile -File tests/pacman_transaction_live.ps1 -Port COM4 -Upgrade -ByName -SysUpgrade`.
The script stages a private pair, checks both previews under a lock marker,
commits the upgrade and repeats it. It verifies both installation reasons,
payloads and `motd -n` before removing only the temporary fixtures.

The [split-package test](../tests/pacman_autodeps.py) traces libalpm's
`access` calls. Add `--legacy` with an older raw kernel path to require
the `stat64` fallback. In the emulated RAMFS it leaves just enough nodes
to install the new dependency and replace the data package, then forces
creation of the final `files` record to fail. It checks the original
versions, reasons and payloads and verifies the retry. The WSL suite
also tests short writes to a payload and to the database during a mixed
transaction.

On a running board use
`pwsh -NoProfile -File tests/pacman_transaction_live.ps1 -Port COM4 -AutoDeps`.
This uses a private root without filling RAMFS. It checks the missing
dependency first, then supplies it and verifies the plan, owner, all
three payloads, application output and recursive removal. Add `-ByName`
to `-AutoDeps` to upgrade in two separate transactions. The test verifies
the old executable and pending update between transactions. For the
emulated counterpart use `python -B tests/pacman_autodeps.py --named`.
It also forces a late failure while writing the data package record,
then checks the original state and retries.

The [named upgrade tests](../tests/pacman_named_upgrade_wsl.py) check
changed file sets, version skips, held locks, malformed repositories,
transitive dependencies, reverse version constraints, conflicting paths
and recovery from short writes under a Linux file size limit.
The pending update list must survive this rollback. The [filter tests](../tests/pacman_updates_wsl.py)
cover locked databases, version and release ordering, dependency cycles,
empty and damaged repositories, the eight-archive limit and output failures.
The [WSL tests](../tests/pacman_upgrade_wsl.py) exercise version
ordering, path changes, file ownership, restrictive permissions, cycles
and an eight-file upgrade at the payload limit. The [fault injection
test](../tests/pacman_upgrade_rollback.py) relinks a private test client.
After verifying all old files and both records have been unlinked, it
injects a short write and ENOSPC in either the last payload or the new
database file list. It compares restored bytes, modes and link counts,
checks that the lock is gone, then upgrades and removes the same package
with the unmodified client. Both faults run through `-U` and `-S --needed`.

`-SelfCheck` stages the production ELF in its own fresh RAMFS tree,
invokes it by absolute path with `-r`, changes only that tree's config
and requires the running client to report the changed file. The fixture
initializer is built with a restricted token and never published as the
normal bootstrap. The original resident command and config stay in place.
The [WSL tests](../tests/pacman_check_wsl.py) also cover missing files,
links, damaged fingerprints, maximum payloads and output failures.

`-Sync` tests a missing provider, searches for matching and nonmatching
terms, checks both package records against the demo payloads before
installation and installs a two-package set by name. It verifies both
owners, rejection of an unowned input archive, installed markers, the
dependency in both directions and the payloads. It changes the final
byte of a private data file, checks that `-Qk` passes and `-Qkk` fails,
then restores the saved original and verifies it byte for byte. It runs
the installed i386 program before removing both temporary trees. The [kernel test](../tests/pacman_sync.py)
also exhausts RAMFS nodes during the second package's database write and
checks rollback, successful retry and reuse of an installed dependency.
Pass a current HD kernel path and `--desktop` to test launching the newly
installed ELF from Apps through `int 0x80`. It compares the output and
desktop frames after dismissing and reopening the result.
The [local query tests](../tests/pacman_local_query_wsl.py) check absolute
path boundaries, duplicate owners, corrupt records, blocked output and
version constraints. The kernel upgrade test checks owners and dependents
after rollback and again after a successful upgrade.
The [installed search tests](../tests/pacman_local_search_wsl.py) exercise
a missing repository, a held lock, old records, boundary lengths, query
conflicts and a short write during replacement. They check both output
streams and the actual files. The live `-Upgrade -ByName` test searches
for `news` before and after the two upgrades. Initially only the
repository has matches. Upgrading the provider adds one installed match,
and upgrading the application adds a second. A failed attempt to upgrade
the application first must preserve its old description.

The [search and info tests](../tests/pacman_search_wsl.py) run the same
i386 client in WSL. They check a busy database lock, query ordering,
unchanged directory metadata, invalid fields and output errors.
The [WSL tests](../tests/pacman_sync_wsl.py)
include an eight-level chain, invalid archives, conflicts and a late short
write. Filesystem events show the order of writes and rollback.

The [print tests](../tests/pacman_print_wsl.py) watch filesystem events
during previews with and without a lock. They cover an obsolete database
that fails during initialization, equal-length changes to installed files,
invalid options, repeated dependencies and output errors. Local archive
cases check literal paths, gzip sizes, a damaged final input and a path
containing a newline. The `-Upgrade` board test previews a program before
and after its required data upgrade, then checks that the old program
still runs until the actual upgrade. In the multi-target kernel and live tests a private lock marker must survive a
failed lookup and a valid preview. Both then compare formatted sizes to
the input files, check for empty directories, install the same programs
and verify that `-Sp --needed` returns an empty plan. Removal tests
also compare eight-package plans to actual removals, reject a ninth
target, exercise dependency cycles and check the summed size of a
multi-file package with its source archive damaged.

The [archive query tests](../tests/pacman_archive_query_wsl.py) check
the i386 client on Linux with a locked or damaged local database,
alternating archive metadata, repeated 64 KiB payloads, a bad gzip CRC,
short input and failed output. File snapshots and inotify check for
unintended changes or transient locks. Both `-Sync -Multi` on the board
and the multi-target kernel test inspect the private archives before
creating the repository. A directory passed as the first input must
produce an error without suppressing the next valid package. The local
database and the binary directory must still be empty before installation.

The [local archive tests](../tests/pacman_multi_upgrade_wsl.py) check
that `-U` uses one lock, reads each archive once and leaves the repository
unopened. They exercise eight full packages, a ninth target, dependency
errors, collisions with input paths and rollback after a short write.
In emulation the client runs out of RAMFS nodes while writing the
second local package's `files` record and must unwind the first package
before a retry. The [dependency test](../tests/pacman_deps.py) also
exercises the 62-character command above with a resident client.

The [installation reason tests](../tests/pacman_reason_wsl.py) cover
explicit targets that also satisfy dependencies, shared providers,
orphan queries, a full dependency list and a failed upgrade that must
restore the old record and payload. They also corrupt the reason on a
removable package. Without a pre-existing lock, `-R`, `-U` and `-S` must
reject the record, preserve the files and leave no lock behind.

The [override tests](../tests/pacman_reason_flags_wsl.py) exercise
both flags, skipped targets, shared providers, invalid combinations
and read-only previews. Short writes test restoration in both directions.
On the board, `-Sync -Multi -GroupRemove` also checks a direct archive
installed with `--asdeps` and a named install with `--asexplicit` that
brings in a second package. Both examples run in a private database.

The [multi-target tests](../tests/pacman_multi_sync_wsl.py) watch the
lock and archive opens on Linux. They cover shared dependencies, explicit
target order, equal-version skips, conflicts and overlapping paths.
The [kernel test](../tests/pacman_multi_sync.py) exhausts nodes only in
emulated RAMFS. Failure occurs while writing the third package's `files`
record. Both the database and payload directories must be empty before
retrying. The same run checks a mixed transaction with one fresh target
and one skipped dependency. Build the `machine` and `--motd` fixtures
before running it.

The [recursive removal tests](../tests/pacman_recurse_wsl.py) cover
shared and explicit providers, transitive dependencies, unrelated
orphans, malformed records, the expanded target limit and locking.
The [fault tests](../tests/pacman_rollback.py) make the second libalpm
list append fail and separately deny a late unlink after both consumers
are gone. They compare the entire restored tree, including reasons.
The [i386 replay](../tests/pacman_recurse.py) checks an occupied metadata
directory and a changed payload. Build the machine and `--motd` fixtures
first. The live `-Recursive` option compares both plans, removes `motd`
with its automatic dependency, runs the remaining `machine` executable,
then reinstalls the pair for the original group tests.

The [group removal tests](../tests/pacman_multi_remove_wsl.py) watch
Linux filesystem events to verify the single lock, reads before deletion
and stable order. They include eight full 64 KiB snapshots, refusal of a
ninth target and detection of changed files before the first deletion.
In kernel emulation, the multi-target test holds the last database
directory busy, verifies all three packages after rollback, runs both
restored Linux programs, then retries the same three-name removal.

On the board, `-Sync -Multi -GroupRemove` first copies two archives
into a new short directory so the `linux :uart` command fits exactly.
Before creating a repository it checks that `-Up` rejects a missing
dependency, lists the supplied paths in dependency order, reports the
stored size and preserves a private lock marker and empty destination.
The test then rejects a duplicate input, installs
the program and its dependency from explicit paths, checks their bytes,
runs the program, removes the packages and checks the temporary directory
is gone. Both packages must appear in `-Qeq` after installation. After
installing by name, the test removes `motd` and reinstalls it. Only
between those two steps should `-Qdt` report `motd-data`. The test also
checks `--query --deps` under a private lock, missing confirmation,
duplicate names and a dependency still required outside the selected
group. With a private lock marker present, it checks that `-Rp` refuses
removal of a required provider, orders the program before its data and reports
the installed ELF size. The marker must survive. The test rechecks all
three payloads and removes `machine` separately
to fit the UART command limit. One request then names `motd-data` before
`motd` and must report removal in the opposite order. The test checks
the database, binary directory, lock and cleanup of the private trees.
Fault injection and the eight-package boundary tests run off board.

## Version comparison utility

The separate `vercmp` tool compiles the unmodified upstream
`src/util/vercmp.c` and `lib/libalpm/version.c`. It exercises the version
comparator independently of the local query frontend.

### Build and compare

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
upstream headers. The standalone `vercmp` executable omits archive and gzip code.

### Run vercmp on the board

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
