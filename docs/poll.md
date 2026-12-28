# Descriptor readiness on Linux i386

The full kernel handles the seven i386 system calls below through
[int 0x80](../kernel/syscall.c). A program can inspect the ends of a
[pipe](pipes.md) and let the other task run until the pipe changes.
The small embedded C2 profile omits these calls and returns `-ENOSYS`.

| Number | ABI | Input |
| --- | --- | --- |
| 82 | select | Pointer to five little-endian words containing nfds, three sets and a timeval pointer |
| 142 | _newselect | The same five arguments in registers |
| 168 | poll | Array of 8-byte pollfd records, count and signed timeout in milliseconds |
| 308, 413 | pselect6, pselect6_time64 | Descriptor sets, timespec and an optional pointer to a mask pointer and size |
| 309, 414 | ppoll, ppoll_time64 | Array, count, timespec, mask pointer and size |

[linux_poll.c](../kernel/linux_poll.c) checks the user ranges before
publishing any results. It accepts unaligned buffers and up to 32 records
or descriptors, including bit 31. Each selected set occupies four bytes.
A ready bit in two sets counts twice. Select reports `-EBADF` for a
selected closed descriptor. Poll ignores negative descriptors and reports
`POLLNVAL` on each closed descriptor. Duplicate records count separately.

* Pipes report readable data and available space, including the normal
  read and write event aliases. The last writer closing causes `POLLHUP`
  even when data remains. A writer without readers gets `POLLERR`.
  Select reports EOF as readable. No priority data is generated.
* Local files, directories and synchronous devices use default read/write
  readiness. A subsequent operation can still fail its access checks.
  Serial output is writable. Input sees only unread bytes of a line
  already buffered in the kernel. The scan never consumes UART bytes.
* A zero timeout performs one scan. Infinite waits can transfer control
  to the other runnable task. The scheduler saves the requested events,
  restores the caller's descriptor table and memory, then rescans user
  buffers. A wait that cannot progress returns `-EAGAIN`.
* A finite positive timeout can report an immediate result. Otherwise
  it returns `-EOPNOTSUPP`. The kernel cannot sleep to a deadline or
  subtract elapsed time. A non-null temporary signal mask also returns
  `-EOPNOTSUPP`. The i386 time64 calls require all 16 bytes of
  the timespec but ignore the high padding word of nanoseconds. The runtime has no asynchronous signal
  delivery, network sockets, preemption or interrupt-driven poll loop.

## Reproduce

Build the [full kernel](../README.md) and the two probes. Run from the
repository root using the dependencies in the [UART guide](uart_elf.md).

```powershell
pwsh -NoProfile -File scripts/build.ps1 -Pack
pwsh -NoProfile -File scripts/build_app.ps1 -LinuxAbi -Source tests/linux_poll.c -Output build/POLL.ELF
pwsh -NoProfile -File scripts/build_app.ps1 -LinuxAbi -Source tests/linux_poll_bitops.c -Output build/POLL_BITS.ELF
wsl -d Ubuntu --exec python3 -B tests/linux_poll.py --linux
python -B tests/linux_poll.py
python -B tests/compact_uart.py --poll
python -B tests/compact_uart.py --reg-bitops
```

The Linux run executes the same static i386 binary with `-h` for the
shared cases. The guest check traces the seven call numbers and four
child exit statuses, including HUP and ERR on the last alias close, checks boundary errors with `-e` and time
layouts with `-t`, then repeats the wait and checks the ABI fixture.
Use `python -B tests/linux_poll.py OLD_KERNEL.bin --legacy` to require
`ENOSYS` on an earlier full kernel without this API. The optional
[GRUB test](grub_pc.md) boots the PC ISO with `--poll` on the test runner.

The portable probe keeps the variable shift in a separate function.
The other variant lets Clang generate `BTS` when building a descriptor set.
Check with `objdump -d -Mintel build/POLL_BITS.ELF`. Only use that variant
on compact RTL built with `REG_BITOPS`. Neither simulator step programs
the physical board.

## ABI references

Compare the [i386 syscall table](https://github.com/torvalds/linux/blob/v6.12/arch/x86/entry/syscalls/syscall_32.tbl),
[pipe events](https://github.com/torvalds/linux/blob/v6.12/fs/pipe.c),
[set selection](https://github.com/torvalds/linux/blob/v6.12/fs/select.c),
[poll(2)](https://man7.org/linux/man-pages/man2/poll.2.html) and
[select(2)](https://man7.org/linux/man-pages/man2/select.2.html).
