# XilianOS offline packages

XPM installs one static i386 executable per package. The regular kernel
carries a small, read-only catalog. Each installation creates an ordinary
file under `/ram/bin` on the [volatile RAM volume](shell.md). No network,
SD write, host upload or FPGA reconfiguration is needed during installation.
Everything installed this way disappears on a kernel restart. The compressed
`-ShellOnly` image omits XPM and the catalog.

The [upstream pacman port](pacman.md) builds separate Linux i386 binaries
from Arch sources. The shell resolves `pacman` specifically to `/ram/bin/pacman`
when that regular file has the owner execute bit. XPM neither installs this
file nor reads the Arch database. Each tool lists its own packages.

## Try it

Start in the shell on a fresh kernel. On the desktop press Q.

```text
xpm -Ss
xpm -S uname
uname -a
xpm -S id
id
xpm -S echo
echo "hello world"
xpm -S wc
cd /ram
write note hello world
wc note
xpm -Q
xpm -R wc
```

`wc note` prints `0 2 11 note` and exits with status 0. The shell's
`write` command stores exactly the characters supplied, without a newline.
The explicit form `linux /ram/bin/wc note` uses the same executable.
The shell reports program exit status on its own line.

| Command | Action |
| --- | --- |
| `xpm -Ss [TERM]` | List the bundled catalog or search names and descriptions by case-sensitive substring |
| `xpm -S NAME` | Create a new file, verify every byte, then register the program |
| `xpm -Q [NAME]` | Show installed names and package versions |
| `xpm -R NAME` | Remove an installed file, keeping the directory |

| Package | Arguments | Input |
| --- | --- | --- |
| [uname](../apps/tools/uname.c) | `-a`, `-m` or `-r` | System name, machine and release from the running kernel |
| [id](../apps/tools/id.c) | `-u` or `-g` | Numeric effective user and group IDs |
| [echo](../apps/tools/echo.c) | Optional `-n`, then arguments | Space-separated arguments, including double-quoted words |
| [wc](../apps/tools/wc.c) | Optional `-l`, `-w` or `-c`, then one path | Regular file, counted in 512-byte chunks with ASCII whitespace |

The command flags are inspired by pacman. XPM has its own built-in catalog
and accepts no external archives, package scripts or repositories. It does
not parse Arch packages or manage dependencies. The tools target the
[Linux i386 ABI](../apps/tools/tool.h) exposed by XilianOS. They have no
dynamic loader or libc dependency. There is one foreground application.

## File ownership and execution

The [installer](../kernel/pkg.c) uses exclusive creation. On write or
readback failure it removes only the new file and its newly created empty
directory, if any. Occupied paths stay untouched. The successful install
marks the RAMFS node and sets mode 0755. Truncation or a successful write
drops the mark. Removing and recreating a file does not transfer ownership.
XPM refuses to uninstall or launch an unmarked file by short name.

Short commands resolve only a registered name at its fixed installation
path. There is no general PATH search. The [loader](../kernel/app.c) reads
the actual RAMFS file and passes the short name as argv[0] and the full
path as AT_EXECFN. Explicit `linux PATH` still loads trusted programs.
The board has no process isolation and the ownership mark only guides
file management.

## Reproduce the checks

```powershell
pwsh -NoProfile -File scripts/packages.ps1
pwsh -NoProfile -File tests/packages.ps1
pwsh -NoProfile -File tests/elf32.ps1
```

The build leaves each unmodified ELF in `build/tool_NAME.elf`. The host
tests cover descriptor exhaustion, a full RAM volume, rollback, open files,
modification and path reuse. Run the [offline kernel tests](shell.md#offline-tests)
to exercise command launch, interrupt entry and the synthetic FAT32 disk.
