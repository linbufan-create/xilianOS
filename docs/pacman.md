# pacman on XilianOS

XilianOS runs a **read-only port of pacman 3.5.4** as a static i386 Linux
executable. It uses the upstream query frontend and libalpm's local package
database. The source comes from the
[Arch release archive](https://sources.archlinux.org/other/pacman/pacman-3.5.4.tar.gz).
This build has no installer, removal transactions, sync client, archive
decompressor, signature verification or current Arch repository support.
Use a trusted, small local database. The guest and kernel share privileges.

## Start a session

Use the full kernel built from this branch, running on the Tang Nano 20K.
The [UART ELF transport](uart_elf.md) and INT 80h are required. Close the
serial terminal before staging. Choose the correct COM port. In PowerShell
run the first command once per fresh kernel session. Use only the second
command to reconnect if pacman is already present.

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

## Query semantics

- Use options before targets. Short options can be combined. The long forms
  `--query`, `--quiet`, `--list`, `--config`, `--dbpath` and `--root` are
  available. The i386 port accepts exact names and does not permute argv.
- The default root is `/ram/`, the default database is `/ram/db/` and the
  configuration is `/ram/pm.conf`. The one supported section is `[options]`
  with an optional `DBPath` directive. An explicit `-b` overrides it. With
  `-r` and no database override, the compiled database path is appended
  below that root. Specify absolute paths.
- The 3.5 local backend obtains names and versions from package directories
  and reads the `%FILES%` section on demand. Listing installed paths reports
  database metadata. It does not check each file's existence or integrity.
  Duplicate names, overlong records and I/O errors cause query failure.
  Detailed package info, dependencies, repository sections and Include
  directives are outside this build.

## Reproduce the port

Use Python 3.9+, PowerShell 7.2+, Clang, LLD (or the Windows Rust toolchain's
rust-lld) and an ELF-capable GNU objdump. Only the initial source fetch needs
network access. For offline use pass `--archive PATH` to the Python builder
or keep the verified tarball under `build/`.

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
arithmetic for the hash load threshold. The build switches three translation
units to `-O0` to avoid BT and BSF on the compact core and checks the linked
disassembly. The [POSIX layer](../ports/pacman/posix.c) uses Linux i386
stat64, fstat64 and getdents64 records. It supports F_OK existence checks
and absolute paths in XilianOS's namespace without symlinks.

## Tests

Use WSL Ubuntu with i386 support and Python 3 for the Linux comparison.
The two offline kernel tests require Unicorn and a full `build/XilianOS.bin`.

```powershell
wsl.exe -d Ubuntu --cd (Get-Location).Path --exec python3 -B tests/pacman_wsl.py -v
pwsh -NoProfile -File scripts/build.ps1 -Pack
python -B tests/pacman_query.py
python -B tests/pacman_stage.py
pwsh -NoProfile -File tests/pacman_live.ps1 -Port COM4
# With the trusted bootstrap already installed
pwsh -NoProfile -File tests/pacman_live.ps1 -Port COM4 -Resident
```

The `-Resident` check uses the shell command and absolute ELF path with
no transfer. The default live test sends the same verified ELF for each query. A separate guest
creates two local databases below a fresh random RAMFS path. The test checks
sorting, quiet and named queries, file lists, an absent package, the dbpath
override and collision refusal. It checks the fixture contents before cleanup
and restores the initial idle shell or HD home view. It never installs the
bootstrap or deletes an existing user database. The offline staging test
also forces node exhaustion late in the bootstrap and checks rollback.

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
upstream headers. No archive library or decompressor is linked.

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
