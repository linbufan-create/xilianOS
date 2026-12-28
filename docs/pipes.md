# Running two Linux i386 programs through a pipe

The full XilianOS kernel supports one anonymous pipe. The
[pipeline program](../apps/tools/pipeline.c) connects a producer's stdout
to a consumer's stdin through that pipe. The producer runs as the [foreground child](fork.md).

* **Default mode** waits for a successful producer before starting the
  consumer. Choose a producer with at most 4096 bytes of stdout.
* **Streaming mode** (`-s`) starts the consumer as soon as the parent
  resumes. A blocked write can hand control to the reader, and an empty
  read can resume the writer. Total output can exceed 4096 bytes. The
  result is the consumer's exit code. It may see partial data on producer
  failure. If it exits early, the kernel discards the suspended producer.
  The runner checks for sched_yield before creating the pipe. An older
  XilianOS kernel without this call returns 125 before either tool runs.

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
search, shell expansion or background job. In default mode a failed producer stops the
pipeline with its exit status. The runner returns 125 on setup failure,
126 on failed execution and 127 on a missing executable.

To stream, install [cat](pacman.md#build-cat-and-head) and minised.
Given a text file `/ram/rows` with at least 600 lines, run this from the
PC with the guest still in `/ram/bin`. The result is line 600.

```powershell
pwsh -NoProfile -File scripts/run_elf.ps1 -Port COM4 -File build/PIPELINE.ELF -Arguments '-s cat /ram/rows | minised -n 600p'
```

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
FD_CLOEXEC belongs to each descriptor. A suspended task counts as a
reader or writer until its last alias closes. Empty reads return zero
once the last writer has closed. With no reader, a nonempty write gives
-EPIPE without SIGPIPE. A stalled nonblocking request returns
-EAGAIN immediately. A blocking request with a runnable peer saves the
caller's frame and resumes the peer. It retries the original request
when ready, reloading any iovec table from the caller's restored memory.
A stall with no runnable peer returns -EAGAIN. A live switch that exceeds
the [snapshot budget](fork.md#sdram-limits) returns -ENOMEM.
Writes through 4096 bytes, including the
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
pwsh -NoProfile -File scripts/build_app.ps1 -LinuxAbi -Source tests/linux_coop.c -Output build/COOP.ELF
python -B scripts/xaur.py -S ddate minised hexd
python -B scripts/makepkg_xos.py xostext
wsl -d Ubuntu --exec python3 -B tests/linux_pipe.py --linux
python -B tests/linux_pipe.py --packages
wsl -d Ubuntu --exec python3 -B tests/linux_coop.py --linux
python -B tests/linux_coop.py
wsl -d Ubuntu --exec python3 -B tests/grub_pc.py --ddate --pipe --coop --hexd
```

The [cooperative probe](../tests/linux_coop.c) transfers 4219 bytes in
each direction. The guest regression also checks EPIPE after reader
close, retry after an oversized switch and cleanup after early consumer
exit. It installs cat and minised with pacman, then checks line 600 of a
5000-byte file. Its syscall trace must show cat writing on both sides of
the first consumer read. The WSL reference skips XilianOS scheduling and
capacity assumptions.

Build PIE.ELF and DEVICES.ELF as described in the
[compact replay](uart_elf.md#compact-rtl-replay) before running these.

```powershell
python -B tests/compact_uart.py --pipe --minised
python -B tests/compact_uart.py --pipe-packages
python -B tests/compact_uart.py --coop --hexd
python -B tests/compact_uart.py --stream-packages
```

The streaming RTL replay has two consecutive phases, each limited to
300 million clocks. Setup includes generating the 5000-byte input,
staging pacman and installing both packages. The second phase begins
only after the simulator verifies the complete setup transcript. It runs
the pipeline, checks the output and deletes the input before halting.
The RAM, CPU and stall pattern continue across the boundary. All other
profiles use one 300-million-clock budget.
