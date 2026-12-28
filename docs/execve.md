# Replace the foreground Linux i386 program

A Linux ABI program can call `execve(path, argv, envp)` through `int 0x80`.
Use EAX 11, EBX for the filename, ECX for the argument vector and EDX for
the environment vector. A successful call enters the new ELF entry point.
The original shell receives the exit status of the replacement. A failure
returns a negative errno to the caller. Native programs use a different ABI.

The [example](../apps/tools/exec.c) passes its remaining arguments and
environment to a program in RAMFS. With pacman staged in `/ram/bin`,
a full kernel running and an idle serial shell, this example queries
the installed database. Change the port to match the board.

```powershell
pwsh -NoProfile -File scripts/build_app.ps1 -LinuxAbi -Source apps/tools/exec.c -Output build/REPLACE.ELF
pwsh -NoProfile -File scripts/run_elf.ps1 -Port COM4 -File build/REPLACE.ELF -Arguments '/ram/bin/pacman -Q'
```

## What carries over

* The PID, current directory and umask stay the same. Descriptors marked
  `FD_CLOEXEC` close only on success. Other aliases retain their shared
  open file position and status flags. The loader needs no spare guest fd.
* Arguments, environment and the original path for `AT_EXECFN` are copied
  before overwriting any application segment. Each vector accepts up to
  16 strings. Strings, pointers, alignment and auxiliary data must fit in
  one 4 KiB page. Empty or null argv supplies an empty argv[0]. Null envp
  supplies an empty environment. The shell's eight-word limit is unchanged.
* The [stack builder](../kernel/linux_stack.c) binds program header address,
  header count and entry after ELF validation. The heap starts at the new
  image end rounded up to 16 bytes. Anonymous mappings and TLS state reset.
  The [entry path](../kernel/app.c) discards the old interrupt frame while
  retaining the original return to the shell.

## Limits and failure cases

The [dispatcher](../kernel/syscall.c) accepts explicit absolute or relative
paths to RAMFS regular files with owner execute permission. No PATH search,
shebang handling, dynamic interpreter or process isolation is provided.
Either [foreground task](fork.md) can replace its image while the other is suspended.
Its PT_LOAD segments including BSS must end at or below `0x400000`. Exec
preserves the caller's PID and the peer's reserved snapshot. A successful
load can still exceed the combined 1144 KiB live switch budget. Use only
trusted code. The 50 KiB C2 recovery build omits this call and returns
`-ENOSYS`. The full compact kernel and PC target share the same loader.
Static TLS still requires the GS extension or the PC target.

| Return | Example |
| --- | --- |
| `-ENOENT` | Empty or missing path |
| `-EACCES` | Directory or file without execute permission |
| `-EFAULT` | Unreadable pointer, vector word or string |
| `-E2BIG` | Too many entries or initial page too small |
| `-ETXTBSY` | An open writer to the target at load time, even with CLOEXEC |
| `-ENOEXEC` | Invalid or unsupported ELF |
| `-ENOMEM` | Large image staging would overlap the old heap or an active mapping |

The writer check runs at load time. It does not lock the file for the
lifetime of the program. Images through 128 KiB use a reserved low buffer.
Larger images need contiguous scratch space below `0x780000`, clear of
both the caller and the incoming segments. RAMFS capacity and the
[ELF layout](../kernel/elf32.h) also constrain the file. On failure the
caller's image, descriptors, heap, mappings and TLS remain in use.

## Reproduce without a board

Use a clean build directory and run the commands from the repository root.
Build EXEC before EXECINIT, which embeds that exact probe. The installer
uses an exclusive test path in a disposable guest. The Linux reference
uses copies in a private temporary directory.

```powershell
pwsh -NoProfile -File scripts/build.ps1 -Pack
pwsh -NoProfile -File scripts/build_app.ps1 -LinuxAbi -Source tests/linux_exec.c -Output build/EXEC.ELF
pwsh -NoProfile -File scripts/build_app.ps1 -LinuxAbi -Source tests/exec_install.c -Output build/EXECINIT.ELF
pwsh -NoProfile -File scripts/build_app.ps1 -LinuxAbi -Source apps/tools/exec.c -Output build/REPLACE.ELF
wsl -d Ubuntu --exec python3 -B tests/linux_exec.py --linux
python -B tests/linux_exec.py
```

The [guest tests](../tests/linux_exec.py) use Unicorn. They exercise
replacement with all four underlying file slots occupied, failed calls,
shared offsets, custom argv and envp, empty vectors and a padded image
that cannot stage until the caller unmaps a page. They check the syscall
trace for number 11 and the final exit. Use `--legacy` with an older
kernel path to check the unsupported-call response.

```powershell
pwsh -NoProfile -File scripts/stage_pacman.ps1 -BuildOnly
python -B scripts/xaur.py -S grepcidr
python -B tests/linux_exec.py --packages
```

This variant uses the example to replace itself with pacman for installation,
integrity checking and removal, and with the installed grepcidr for matching
and non-matching file input. For independent CPU paths, add `--execve` to
the [compact RTL replay](uart_elf.md#compact-rtl-replay) or the
[GRUB ISO test](grub_pc.md) after their normal prerequisites. With xostext
and grepcidr built, `--execve --grepcidr` on the ISO test also runs both
replacements through the PC interrupt gate.

To exercise the complete transaction on compact RTL, build PIE.ELF and
DEVICES.ELF as described in the UART guide, then run the command below.
The simulation checks the exact transmitted bytes, including the negative
filter result and the package list after removal. This profile uses a
single archive. Run the `--repo` replay separately.

```powershell
python -B tests/compact_uart.py --execve --exec-packages
```
