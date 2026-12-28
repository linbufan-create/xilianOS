# Private file mappings on Linux i386

The full Tang and PC profiles can map readable RAMFS and FAT32 regular
files. [linux_filemap.c](../kernel/linux_filemap.c) makes a private copy
in contiguous pages at map time. It uses positioned VFS reads, so `dup`
aliases keep their current position and no new file slot is consumed.
Closing or unlinking the file leaves the copy intact. Neither writes to
the copy nor a later `munmap` change the file. Later file changes do
not update the copy.

| i386 int 0x80 | Arguments |
| --- | --- |
| 90, old mmap | EBX points to six little-endian words for address hint, length, protection, flags, fd and a page-aligned **byte** offset |
| 192, mmap2 | EBX through EBP supply the same fields, with the last in **4096-byte units** |
| 91, munmap | Page-aligned start and nonzero byte count rounded up to pages |

See the [i386 syscall table](https://github.com/torvalds/linux/blob/v6.12/arch/x86/entry/syscalls/syscall_32.tbl),
[mmap2 units](https://man7.org/linux/man-pages/man2/mmap2.2.html)
and [Linux mapping semantics](https://man7.org/linux/man-pages/man2/mmap.2.html).
The small `XOS_NO_EXECVE` profile keeps only anonymous read/write `mmap2`
and `munmap`.

## Limits of the flat address space

- Use `MAP_PRIVATE` and `PROT_READ`. Optional `PROT_WRITE` and `PROT_EXEC`
  are accepted. The flat CPU cannot enforce page permissions. The full
  kernel ignores historical `MAP_DENYWRITE` and `MAP_EXECUTABLE` flags.
- The allocator rounds up to a whole page. Even a one-byte request can
  see the remaining file data on that page. The unused end of the last
  file page is zero. There is no fault delivery for `SIGBUS`, so empty
  files and ranges containing a whole page beyond EOF fail up front
  with `-EOPNOTSUPP`. Failed reads release the allocation.
- An invalid fd returns `-EBADF`. Write-only descriptors return `-EACCES`,
  including pipe write ends. Readable pipes, devices and directories return
  `-ENODEV`. `MAP_SHARED`, `MAP_FIXED` and `mprotect` remain unsupported.
- [Fork](fork.md) accounts for these pages just like anonymous memory.
  Both copies consume space. Programs still need a compatible static
  image. Reading the bytes of an ELF file does not resolve shared libraries.

## Resize an anonymous mapping

The full kernel supports [mremap](https://man7.org/linux/man-pages/man2/mremap.2.html)
on a contiguous range within **one** anonymous allocation. In i386 syscall
163, EBX holds the page-aligned start, ECX and EDX the old and new lengths
in bytes, and ESI the flags. Both lengths must be nonzero and round up to
4 KiB. Callers must use the returned address after success.

- A shrink releases the excess pages. In-place growth zeros the new pages.
  If the next pages are busy, flags 0 gives `-ENOMEM`. With
  `MREMAP_MAYMOVE` (1), the kernel can reserve a disjoint run, copy the
  old pages, then release the original span. Failed allocations leave the
  old mapping intact. Relocation needs enough free space for the new run.
- A hole, a reserved page or crossing an allocation boundary gives `-EFAULT`.
  File snapshots cannot be resized. `MREMAP_FIXED` and
  `MREMAP_DONTUNMAP` are unsupported. The kernel tracks each allocation
  separately even when neighboring Linux mappings could have merged.
- For a specific address use `MAP_FIXED_NOREPLACE` (0x100000) with a
  private file or anonymous mmap. A page-aligned request inside the
  application arena either takes exactly that range or returns `-EEXIST`.
  This protects existing allocations, the image, the heap and the live
  fork reservation. Unaligned hints fail with `-EINVAL` and ranges outside
  the arena with `-ENOMEM`. Omit `MAP_FIXED`. C2 retains the small
  anonymous allocator and has no remap syscall.

```powershell
pwsh -NoProfile -File scripts/build_app.ps1 -LinuxAbi -Source tests/linux_remap.c -Output build/REMAP.ELF
pwsh -NoProfile -File tests/maps.ps1
pwsh -NoProfile -File tests/linux_snapshot.ps1
wsl -d Ubuntu --exec python3 -B tests/linux_remap.py --linux
python -B tests/linux_remap.py
python -B tests/compact_uart.py --remap
```

[The same probe](../tests/linux_remap.c) runs against Linux and XilianOS.
Only the guest checks the reserved RAM and allocation boundary policy.
The host page tests also force a failed move in a full arena and verify
file and anonymous page identity through two process switches.

## Reproduce

Build in a separate checkout with the regular kernel, [pacman](pacman.md)
bootstrap and [qprint](aur.md) artifacts. The FAT test uses the synthetic
fixture from `pwsh -NoProfile -File tests/board.ps1 -BuildOnly -Idt`.

```powershell
pwsh -NoProfile -File scripts/build_app.ps1 -LinuxAbi -Source tests/linux_filemap.c -Output build/FILEMAP.ELF
wsl -d Ubuntu --exec python3 -B tests/linux_filemap.py --linux
python -B tests/linux_filemap.py
python -B tests/linux_filemap.py --fat
python -B tests/linux_filemap.py --package
python -B tests/compact_uart.py --filemap --qprint
python -B tests/compact_uart.py --filemap-packages
```

The [probe](../tests/linux_filemap.c) checks both ABIs, partial pages,
offsets, invalid descriptors, unlink, fork and partial unmapping. Its
Linux mode omits XilianOS-specific limits. The package test compares
every mapped byte of the installed qprint ELF to ordinary reads, then
runs the program and checks the package before removal. The [PC ISO
test](grub_pc.md) accepts `--packages --aur --filemap --qprint`.
These are separate from testing a new kernel on physical hardware.
