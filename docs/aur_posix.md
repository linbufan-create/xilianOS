# POSIX calls for automatic AUR builds

The [automatic builder](aur.md#automatic-c-packages) links the
[descriptor and memory wrappers](../ports/aur/auto/posix.c) into its
static i386 runtime. No kernel change is required. Applications include
`<unistd.h>`, `<fcntl.h>`, `<sys/mman.h>` and `<errno.h>` as needed.

| Calls | Behavior on the full XilianOS kernel |
| --- | --- |
| `dup`, `dup2`, `dup3` | Aliases share the open file description and offset. `dup3` accepts zero or `O_CLOEXEC`. |
| `pread`, `pwrite` | Pass a sign-extended 32-bit `off_t` to the i386 positioned I/O calls. The descriptor's offset is unchanged. The kernel honors append mode even for positioned writes. |
| `getpagesize`, `mmap`, `munmap` | Convert nonnegative, 4096-byte aligned offsets to page units for `mmap2`. Anonymous private pages require read and write. Readable regular files support private snapshots. |
| `mremap` | Shrink or grow an anonymous mapping. Use `MREMAP_MAYMOVE` to allow relocation. Fixed remapping, retaining the old range and resizing file snapshots are unsupported. |

The wrappers return `-1` or `MAP_FAILED` on error and set `errno`.
Unsupported mapping modes such as `MAP_SHARED` can return `EOPNOTSUPP`.
A private file mapping copies data at map time and has no writeback.
Pages wholly beyond the end of a file are rejected. The flat address
space does not enforce hardware access protections or provide isolation.
The kernel's [file snapshot](../kernel/linux_filemap.c) and
[page allocator](../kernel/linux_memory.c) define the supported subsets.
The small recovery kernel has fewer mapping operations.

## Regression

After building the full kernel, with Unicorn and a Linux i386 execution
environment available, run the [cross-check](../tests/aur_posix.py).
On Windows it uses WSL Ubuntu for the Linux side.

```powershell
python -B tests/aur_posix.py
```

The same ELF runs on Linux and on the emulated XilianOS kernel. It checks
shared and independent offsets, duplicate descriptor errors, a file snapshot
at a nonzero page offset, copy isolation, zero-filled pages, resize and
unmap errors. The XilianOS run also checks rejection of shared mappings.
The test uses disposable files and does not access a board.
