# Shell and Linux i386 working directories

The shell starts in `/sd` for compatibility with bare FAT filenames.
`cd` without a path selects the volatile RAM workspace. A physical card is
optional. The following session starts with an empty RAMFS.

```text
cd /ram
mkdir project
cd project
write todo hello
cp todo copy
append copy !
cat ./copy
cd ..
pwd
linux :cwd /ram
pwd
cd -
ls
```

The two calls to `pwd` print `/ram`. The [guest](../tests/linux_cwd.c) runs
through INT 80h, switches to `/dev` before exit and leaves the shell directory
alone. The final listing shows both files under `/ram/project`.

- Use `.`, `..` and repeated forward slashes. Intermediate components must be
  directories. A failed change keeps both the current and previous paths.
  `cd -` validates its destination again. A removed directory cannot be restored.
- Root listings retain SD contents. `mounts` lists the fixed mount names.
  `/sd/ram` belongs to the card. Absolute `/ram` belongs to RAMFS.
- The shell line limit is 63 printable characters. Guest paths accept 255
  bytes before NUL. The resolved path has room for 259 bytes including the
  implied `/sd/` prefix but excluding the terminator.
- The [i386 syscall table](https://github.com/torvalds/linux/blob/master/arch/x86/entry/syscalls/syscall_32.tbl)
  assigns 12 and 183 to chdir and getcwd. The [kernel return convention](https://github.com/torvalds/linux/blob/master/fs/d_path.c)
  counts the trailing NUL. A short buffer returns -ERANGE and a bad user
  address returns -EFAULT. This implementation cannot detach an active RAM
  directory. Removing it returns -EBUSY. There are no symlinks or namespaces.
- `run` resolves its executable in the shell. Native application file calls
  still use the original mount rules. Use absolute paths inside those apps.
  The `save` destination is always a new root filename on the SD card.

## Offline tests

Run the path unit tests with GCC. The optional end-to-end test needs
Python with Unicorn 2.1.4. These commands never contact a board.

```powershell
pwsh -NoProfile -File tests/path.ps1
pwsh -NoProfile -File scripts/build.ps1 -Pack
python -B tests/boot_i386.py
pwsh -NoProfile -File tests/board.ps1 -BuildOnly -Idt
python -B tests/boot_i386.py --fixture
```

The emulator runs the flat kernel and its static ELF programs in an 8 MiB
address space. The harness provides UART input and constructs interrupt
entry frames using the guest IDT. The guest executes the handler and IRETD.
The fixture links a synthetic FAT32 partition into the kernel, including a
native libc test. Neither run checks compact FPGA instruction decoding, timing,
physical SD media or video output.
