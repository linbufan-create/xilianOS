# One foreground child on Linux i386

The full Tang and PC kernels implement a bounded subset of
[fork](https://man7.org/linux/man-pages/man2/fork.2.html) and
[waiting for a child](https://man7.org/linux/man-pages/man2/waitpid.2.html).
The child runs first. It can give control back before exiting with
[sched_yield](https://man7.org/linux/man-pages/man2/sched_yield.2.html)
or by blocking on an anonymous pipe. The [pipeline example](pipes.md)
uses this to pass more data than fits in the pipe at once. There is no
timer preemption. Computation or serial input can still monopolize the CPU.

The [spawn tool](../apps/tools/spawn.c) makes the system calls directly.
It runs a RAMFS program with its arguments and environment, waits, prints
the child's exit code and returns that code to the shell. For example,
with the [calendar port](aur.md) already installed in an idle full kernel,
close other serial terminals and use the board's serial port.

```powershell
pwsh -NoProfile -File scripts/build_app.ps1 -LinuxAbi -Source apps/tools/spawn.c -Output build/SPAWN.ELF
pwsh -NoProfile -File scripts/run_elf.ps1 -Port COM4 -File build/SPAWN.ELF -Arguments '/ram/bin/ddate 29 2 2024'
```

The date conversion prints `St. Tib's Day, 3190 YOLD`. The resumed parent
prints `child exit 0`. With 2023 instead, the calendar program rejects the
date and the parent reports 255. A missing program gives 127.

## Call contract

The [dispatcher](../kernel/syscall.c) accepts these Linux i386 `int 0x80`
calls. The native XilianOS API is unchanged. The C2 recovery build omits
fork, wait, sched_yield and execve.

| EAX | Arguments in register order | Result |
| --- | --- | --- |
| 2, fork | None | Zero in child, child PID in restored parent |
| 11, execve | EBX path, ECX argv, EDX envp | [Replace this image](execve.md) and retain its PID |
| 1 or 252, exit or exit_group | EBX code | Restore the suspended parent or return to the shell |
| 7, waitpid | EBX selector, ECX status, EDX options | Return the reaped child PID |
| 158, sched_yield | None | Run the peer if ready. Return zero when resumed or if no peer can run |
| 114, wait4 | As for waitpid, ESI null | Same result, no resource accounting |

Each shell launch starts with PID 1, parent 0. The first child has PID 2
and parent 1. Subsequent children count upward through 32767 before
wrapping to 2. One thread runs per process. The group and session are 1.

* Wait accepts the child's PID, -1 or 0 for the caller's group. Status
  may be null. Otherwise the low eight bits of the exit code are stored
  in bits 8 through 15 of a 32-bit word. Only normal exits are delivered.
  WNOHANG returns zero with the status word untouched while the child
  lives. A blocking wait resumes the child if it can run. A child blocked
  on a pipe may need the parent to close or drain an endpoint first.
  Such a wait returns `-EAGAIN`. WUNTRACED and WCONTINUED are accepted.
* Child exit restores the parent and leaves one status for collection.
  A pending wait collects it immediately. Parent exit ends the foreground
  job and discards any suspended child without running user cleanup.
  XilianOS does not reparent children or leave background processes.
* A second fork while the child is running or still awaiting collection
  returns `-EAGAIN`. A missing or already reaped child gives `-ECHILD`.
  Invalid options, an invalid status address or a non-null resource usage
  pointer give `-EINVAL`, `-EFAULT` or `-EOPNOTSUPP` respectively for a
  matching child. These errors leave the result available for retry.
* On successful fork the child inherits the parent's working directory,
  umask, file descriptor table and TLS. Changes to descriptor numbers
  and CLOEXEC bits are private. File positions, directory cursors and
  status flags belong to the shared open file descriptions. The child
  can close its aliases without releasing a file still open in the parent.
  There are four underlying VFS slots across both tables. Filesystem
  changes persist. RAMFS keeps a suspended task's current directory busy.
* The [interrupt gate](../kernel/app.c) restores the original stack frame
  and nonvolatile registers. Exiting a child switches to the kernel stack
  before copying back the parent's memory. Both GDT-based PC TLS and
  the optional compact GS descriptor and selector are restored.

## SDRAM limits

The [memory manager](../kernel/linux_memory.c) checks capacity and conflicts
before copying anything. The fixed half-open interval `[0x400000,0x600000)`
must be free. A conflicting heap or mapping, or a snapshot too large for
the interval, gives `-ENOMEM` without creating a child.

| Contents of the 2 MiB snapshot | Size |
| --- | --- |
| Mapping ledger | 4 KiB |
| Full application stack, `[0x780000,0x7f0000)` | 448 KiB |
| Program and heap from `0x100000` through the break rounded up to a page, plus every live anonymous or [private file](filemap.md) page | At most 1596 KiB combined |

A fork followed directly by child exit needs only the parent snapshot.
A live switch packs the parent from the low end and the child from the
high end. Two ledgers and two stacks leave **1144 KiB in total** for
page-rounded images, heaps and private mappings. Capacity is checked
before saving the outgoing task. Failure returns `-ENOMEM` to the caller
without changing the suspended task or consuming a pipe byte. A successful
execve or heap expansion does not guarantee a future switch will fit.
Shrink the heap or release unused mappings before retrying. A child can
still exit and restore its parent without a second snapshot.

While both tasks are live, the reservation excludes brk growth, mmap2,
[mremap](filemap.md#resize-an-anonymous-mapping), munmap and syscall
buffers. A snapshot preserves mapping type and allocation boundaries. It is reinstated on every successful execve.
The [loader](../kernel/elf32.c) checks each new image including BSS
against `0x400000` before writing any segment. A larger file can use
the high ELF staging area only when that area is free. There is no MMU.
A direct store by a misbehaving guest can corrupt the snapshot or kernel.
Run trusted executables only. There is no clone, vfork, signal delivery,
dynamic interpreter, general shell pipeline or background scheduling.

## Reproduce offline

Run from a clean checkout with the project toolchains. The Linux reference
runs the same i386 binaries in a private WSL directory. The guest test
uses Unicorn and a disposable XilianOS image. It checks nested and failed
fork attempts, registers, flags, memory, descriptor aliases, cwd, umask,
TLS where available, wait retries and syscall ordering.

```powershell
pwsh -NoProfile -File tests/maps.ps1
pwsh -NoProfile -File tests/linux_snapshot.ps1
pwsh -NoProfile -File tests/linux_fs.ps1
pwsh -NoProfile -File scripts/build.ps1 -Pack
pwsh -NoProfile -File scripts/build_app.ps1 -LinuxAbi -Source tests/linux_fork.c -Output build/FORK.ELF
pwsh -NoProfile -File scripts/build_app.ps1 -LinuxAbi -Source apps/tools/spawn.c -Output build/SPAWN.ELF
wsl -d Ubuntu --exec python3 -B tests/linux_fork.py --linux
python -B tests/linux_fork.py
```

For the package path, also build [EXEC.ELF and EXECINIT.ELF](execve.md).
The child can replace itself repeatedly, including with an image too
large for the low 128 KiB buffer. The test checks the parent after these
replacements and runs pacman and the installed calendar program as children.

```powershell
pwsh -NoProfile -File scripts/stage_pacman.ps1 -BuildOnly
python -B scripts/xaur.py -S ddate
python -B tests/linux_fork.py --packages
```

After the [RTL prerequisites](uart_elf.md#compact-rtl-replay), run the
two replays separately to stay within the existing cycle budget. The
second tests installation, integrity, two child exit codes and removal.

```powershell
python -B tests/compact_uart.py --fork
python -B tests/compact_uart.py --fork-packages
```

Use `--fork --ddate` on the [GRUB CD test](grub_pc.md) with pacman,
xostext and the ddate carrier built. It enters the kernel through
Multiboot and checks the serial output from the guest.
