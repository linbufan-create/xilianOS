# Running a Linux i386 ELF over USB serial

The full kernel can load a trusted static ELF from the idle shell with no
filesystem writes or kernel restart. Close the serial terminal first. The
compressed `-ShellOnly` kernel, older installations, and the FPGA boot ROM do
not implement ELF1. Only the transport is file-free. Guest code has the same
privileges as the kernel, including access to memory, devices and files.
Use only binaries you trust. The script expects a terminating guest with
text output and no stdin prompts.

## Offline layout check

Build the two probes or substitute your own files. Python 3 and host GCC
are sufficient to check existing files. No board or open serial port is needed.

```powershell
pwsh -NoProfile -File scripts/build_app.ps1 -LinuxAbi
pwsh -NoProfile -File scripts/build_app.ps1 -LinuxAbi -Source tests/linux_large.s -Output build/LARGE.ELF
python -B scripts/check_elf.py build/ABI.ELF build/LARGE.ELF
```

The [checker](../scripts/check_elf.py) compiles a temporary
[helper](../scripts/check_elf.c) under `build/` once per invocation. Each file
is opened read-only and staged in host memory using the kernel's
`elf32_stage`. It applies the sender's OSABI restriction (System V or Linux),
calls `elf32_prepare` with mapped program headers required, and constructs
the Linux initial stack with only `:uart` in `argv`. The helper never jumps
to the entry point.

Compare `end` (exclusive, including BSS) with `ceiling` (the first unavailable
address). For a large image, even extra bytes outside loadable segments
lower the staging address and can cause a rejection. Each file gets an
`OK` line with entry, program table and stack information or a `REJECT` line
with a reason. The command checks all inputs and exits with 0 for all
accepted, 1 for any rejection, or 2 for a usage or setup error.
**Layout only.** This check cannot establish instruction or syscall
compatibility, guest safety, or successful execution on a particular board.

## Run trusted probes on the board

Use the port connected to the idle shell. These commands transfer and
execute the binaries.

```powershell
pwsh -NoProfile -File scripts/run_elf.ps1 -Port COM4 -File build/ABI.ELF -Arguments 'alpha "two words"'
pwsh -NoProfile -File scripts/run_elf.ps1 -Port COM4 -File build/LARGE.ELF
```

The first probe checks registers, startup stack, environment, auxiliary vector
and errno. It returns 37 for the example or 11 for `wrong`. The second uses
`write` on data placed beyond byte 131072 and prints `i386 high segment OK`
before returning 0. A completed transfer can still produce a nonzero guest
exit code. The script reports that status separately from transport errors.
`argv[0]` is `:uart`. Use at most seven more words and 63 printable ASCII
characters including `linux :uart `. The kernel must support INT 80h.

## Layout and protocol

The same [loader](../kernel/elf32.c) validates filesystem and UART images.
Use little-endian ELF32 ET_EXEC with at most 16 program headers, the complete
program table in a PT_LOAD, and an entry backed by executable file bytes.
Use the compact instruction subset. Dynamic linking, TLS, standard high
Linux link addresses and memory isolation are unavailable.

- Up to 128 KiB uses the original low staging area at 0x40000. RAMFS still
  starts at 0x60000 and ends at 0x100000.
- Larger files through 3 MiB use `(0x780000 - file_size) & ~15`. The loadable
  segments, **including BSS**, must fit between 0x100000 and that address.
  The temporary copy becomes reusable after installation. The limit is on
  file size and does not guarantee every layout will fit.
- The [host](../scripts/run_elf.ps1) checks the shell banner and sends
  `linux :uart` with optional arguments at 562500 baud, 8N1. Only after
  `XOS ELF1` does it write two eight-digit uppercase hexadecimal fields for
  file size and IEEE CRC32. The [receiver](../kernel/elf_uart.c) requests
  each block with `NEXT`. Send up to 512 file bytes encoded as uppercase hex
  per block, with no separators or terminators. Replies end in CRLF.
- `ELF OK` confirms the checksum. The loader then validates all segments
  before installing any of them. Invalid hex, size errors, UART faults,
  receive timeouts and checksum failures abort the transfer. Reconnect to
  an idle shell before retrying. CRC checks transmission errors only.

## Reproduction

Build the full kernel and both probes above. For offline checks use GCC
and the existing Unicorn environment. For the live comparison use WSL
Ubuntu with i386 support and an idle board already running that kernel.

```powershell
python -B tests/check_elf.py
pwsh -NoProfile -File tests/elf32.ps1
python -B tests/uart_elf.py
pwsh -NoProfile -File tests/linux_live.ps1 -Port COM4 -KernelPath build/XilianOS.bin -Uart
```

The host tests cover the 3 MiB boundary, the first byte beyond it, BSS
overlap and out-of-range staging. The emulator injects malformed packets,
checks for unexpected interrupts on rejection, and verifies a RAMFS file
survives the transfers. The live test rebuilds the trusted ABI probe,
checks for one byte-identical copy inside the supplied local kernel and
compares Linux and board output. It cannot read back the running kernel.
Omit `-Uart` for earlier kernels that only support the embedded ABI probe.
The test restores the initial idle shell or HD Files home view.
