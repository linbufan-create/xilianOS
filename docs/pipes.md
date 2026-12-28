# Running two Linux i386 programs through a pipe

The full XilianOS kernel supports one anonymous pipe. The
[pipeline program](../apps/tools/pipeline.c) connects a producer's stdout
to a consumer's stdin through that pipe. The producer runs as the
[foreground child](fork.md). Its parent waits for a successful exit,
then replaces itself with the consumer. The two programs run in sequence.
Choose a producer that will finish within **4096 bytes** of stdout.
A reader that needs its producer to keep running cannot make progress.

## Try it

Use a full kernel built with pipe support and [install the reviewed
ports](aur.md#install-by-name) in RAMFS. Keep the board's monitor on
the shell, run `cd /ram/bin` there and close any serial terminal. Build
the runner on the PC, then send it to the board. PowerShell single quotes
keep the vertical bar inside the guest argument list.

```powershell
pwsh -NoProfile -File scripts/build_app.ps1 -LinuxAbi -Source apps/tools/pipeline.c -Output build/PIPELINE.ELF
pwsh -NoProfile -File scripts/run_elf.ps1 -Port COM4 -File build/PIPELINE.ELF -Arguments 'ddate 1 1 2026 | minised s/Chaos/XOS/'
pwsh -NoProfile -File scripts/run_elf.ps1 -Port COM4 -File build/PIPELINE.ELF -Arguments 'pacman -Q minised | minised s/minised/XOS/'
```

The first run converts a Gregorian date and changes the season name,
producing `Sweetmorn, XOS 1, 3192 YOLD`. The second reads the installed
package version and prints `XOS 1.16-2`. Only the runner interprets the
single `|` argument. It expects explicit relative or absolute executable
paths and forwards the environment to both programs. There is no PATH
search, shell expansion or background job. A failed producer stops the
pipeline with its exit status. The runner returns 125 on setup failure,
126 on failed execution and 127 on a missing executable.

## ABI and limits

These are Linux i386 `int 0x80` calls. The C2 recovery build omits them.
The references are [pipe(2)](https://man7.org/linux/man-pages/man2/pipe.2.html),
[pipe(7)](https://man7.org/linux/man-pages/man7/pipe.7.html) and
[F_GETPIPE_SZ](https://man7.org/linux/man-pages/man2/F_GETPIPE_SZ.2const.html).

| EAX | Name | Registers and behavior |
| --- | --- | --- |
| 42 | pipe | EBX points to two 32-bit descriptors, read end then write end |
| 331 | pipe2 | Same pair, ECX accepts O_CLOEXEC and O_NONBLOCK |
| 3, 4, 145, 146 | read, write, readv, writev | Byte stream with no file position |
| 54 | ioctl | FIONREAD (0x541b) stores the unread byte count through EDX |
| 55, 221 | fcntl, fcntl64 | Flags, descriptor duplication and F_GETPIPE_SZ (1032) |

Creation returns zero on success. Invalid flags or a bad pair address
leave the descriptor table alone. A second pipe needs both ends of the
first to be closed, otherwise creation returns -ENFILE. Fewer than two
free descriptor numbers gives -EMFILE. The two descriptions use none of
the four VFS slots. fstat reports a FIFO, and seeks give -ESPIPE.

Aliases from dup, dup2, dup3, fcntl and fork share the endpoint status.
FD_CLOEXEC belongs to each descriptor. A suspended parent counts as a
reader or writer until its last alias closes. Empty reads return zero
once the last writer has closed. With no reader, a nonempty write gives
-EPIPE without SIGPIPE. A full FIFO or an empty FIFO with a writer gives
-EAGAIN when progress is impossible, **even in blocking mode**. There is
no scheduler or signal delivery. Writes through 4096 bytes, including the
combined length of a writev, require room for the entire request. Larger
writes can return a short byte count. The buffer is volatile and cannot
be resized. As elsewhere in XilianOS, only run trusted code.

## Reproduce the checks

Build the runner as above and follow the [GRUB prerequisites](grub_pc.md)
for the PC ISO. These tests run in isolated Linux or emulated sessions.
The guest tests check syscall order, child and parent redirection, output
and failure cases. The Linux reference uses the same binaries. The
compact RTL checks use separate invocations to keep the cycle budget.

```powershell
pwsh -NoProfile -File tests/linux_fs.ps1
pwsh -NoProfile -File tests/ramfs.ps1
pwsh -NoProfile -File scripts/build.ps1 -Pack
pwsh -NoProfile -File scripts/build_app.ps1 -LinuxAbi -Source tests/linux_pipe.c -Output build/PIPE.ELF
pwsh -NoProfile -File scripts/stage_pacman.ps1 -BuildOnly
python -B scripts/xaur.py -S ddate minised
python -B scripts/makepkg_xos.py xostext
wsl -d Ubuntu --exec python3 -B tests/linux_pipe.py --linux
python -B tests/linux_pipe.py --packages
wsl -d Ubuntu --exec python3 -B tests/grub_pc.py --ddate --pipe
```

Build PIE.ELF and DEVICES.ELF as described in the
[compact replay](uart_elf.md#compact-rtl-replay) before running these.

```powershell
python -B tests/compact_uart.py --pipe --minised
python -B tests/compact_uart.py --pipe-packages
```
