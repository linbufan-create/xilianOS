# Compile a C package inside XilianOS

The [xtcc driver](../ports/aur/tinycc/xtcc.c) uses [TinyCC 0.9.27](https://bellard.org/tcc/tcc-doc.html)
to compile C, assemble i386 sources, write relocatable objects and link
static ELF32 programs. These operations run in the guest on the same CPU
as the shell. The PC supplies a compiler, a runtime object and headers
once per RAMFS session. It also handles Git and upstream HTTPS.
For automatic installation see [xaur -S](aur_sync.md). The commands
below also expose each step separately. The [native client](aur_client.md)
extracts source. The [packager](aur_guest.md)
creates an installation archive and [pacman](pacman.md) installs it.

Only run trusted inputs. The compiler, compiled programs and kernel share
a flat address space. There is no sandbox. A successful link cannot
guarantee that the compact core implements every instruction in the result.

## Bootstrap

Use the [host tools](compiler.md), Git and a Zig distribution including
its matching musl source tree. The tested Zig version is 0.17.1 on
Windows x64. Run in the XilianOS checkout.

```powershell
python -B ports/aur/tinycc/build.py
python -B scripts/prepare_tinf.py
python -B ports/aur/client/build.py --fetch rot13
```

The last command prints a source digest and a new directory. Assign that
directory to `$client`. The source courier embeds the checked .SRCINFO and
compressed source. It contains no prebuilt rot13 executable. For an offline
rebuild use `--snapshot PATH` with a previously inspected AUR clone, or
supply a [private mirror](aur_network.md). The example expects rot13 3-3.

The first build fetches the TinyCC release under `build/tinycc-src`. Use
`--source DIR` for an existing Git clone at the same revision. If Zig is
installed via a shim, specify `--musl PATH` to its matching `lib/libc/musl`.
The [build script](../ports/aur/tinycc/build.py) reads pinned Git objects
and never runs upstream configure scripts. Outputs under `build/tinycc` are
local development artifacts.

| File | Purpose |
| --- | --- |
| `stage.elf` | Create `/ram/xtcc` and `/ram/xlib.o` exclusively and verify the writes |
| `xtcc.elf` | Compiler itself. Staging once allows multiple invocations |
| `xlib.o` | Relocatable startup code, XilianOS libc and selected helper routines |
| `xmakepkg.elf` | Package the guest-built executable with its metadata |
| `rtc.elf` | PC-only test for a fixed leap-day clock in QEMU |

## Run the guest commands

Use a fresh full XilianOS session with the Linux i386 ABI, static GS TLS and
enough RAMFS space. The compact RTL test enables both `GS_TLS` and
`REG_BITOPS`. No physical board or persistent storage is needed for the tests
below. Send the SDK's `stage.elf` through the [UART ELF loader](uart_elf.md).
Continue only after `TinyCC SDK ready` and `Exit 0`. The shell command
format is `linux /ram/xtcc [-c] /ram/output [-I/path] [-DNAME=value] input ...`. The output must be
a fresh RAMFS path. The assembler accepts AT&T syntax.

```text
cd /ram
write g.c int f(void);int main(){return f()+7;}
write h.s .globl f; f: movl $35,%eax; ret
linux /ram/xtcc -c /ram/g.o g.c
linux /ram/xtcc -c /ram/h.o h.s
linux /ram/xtcc /ram/y g.o h.o
linux /ram/y
```

The expected exit code is 42. To build rot13, transfer the **client**
`stage.elf` as well. Wait for `Staged /ram/xaur and /ram/aur` and `Exit 0`.
Start with unused `/ram/xsrcinfo`, `/ram/xprogram` and `/ram/local.pkg.tar`
paths. The shell's `cp` must only be used on a fresh destination here.

```text
linux /ram/xaur resolve rot13
linux /ram/xaur extract rot13
linux /ram/xtcc /ram/xprogram /ram/src/rot13/rot13.c
linux /ram/xprogram XilianOS
cp /ram/aur/rot13/.SRCINFO /ram/xsrcinfo
```

Check for `KvyvnaBF` followed by a space, newline and `Exit 0`. Transfer
`build/tinycc/xmakepkg.elf`. It should report `Built rot13 3-3 in /ram/local.pkg.tar`.
Stage `build/pacman_bootstrap.elf` once if needed. Inspect the archive
before installation.

```text
pacman -Qpil /ram/local.pkg.tar
pacman -U --noconfirm /ram/local.pkg.tar
pacman -Qkk rot13
linux /ram/bin/rot13 KvyvnaBF
pacman -R --noconfirm rot13
```

## Reproduce

The [integration test](../tests/aur_tinycc.py) drives the real shell and
checks all replies including overwrite refusal. Without `--client` it runs
only the C and assembly example. Build the full Tang kernel and
[pacman bootstrap](pacman.md) before the complete test.

```powershell
python -B scripts/build_pacman.py
pwsh -NoProfile -File scripts/stage_pacman.ps1 -BuildOnly
python -B tests/aur_tinycc.py --client "$client/stage.elf"
python -B tests/aur_tinycc.py --rtl --client "$client/stage.elf"
```

The first test uses Unicorn with an opt-in model of the compact GS slot.
The second uses MSYS2 Verilator with the adjacent Xilian-32 checkout,
byte RAM with stalls and port-level COM1. The compiler test has a separate
cycle budget because it transfers a full SDK and compiles several programs.
The byte-for-byte UART checks and fault handling are unchanged.

For the PC target, build with `pwsh -NoProfile -File scripts/build_pc.ps1`.
In WSL from the same checkout, set `$client` to the client output directory using its WSL path.

```sh
python3 -B scripts/grub_iso.py
python3 -B tests/aur_tinycc.py --iso build/pc/XilianOS.iso --client "$client/stage.elf"
```

This boots BIOS and GRUB in QEMU. The test sets a virtual UTC clock and
checks [PC RTC calls](aur_config.md) before running the compiler. The
[network regression](aur_network.md) can supply the source over modeled
COM2 in the Unicorn guest.

## Earlier manual workflow validation

These hashes and cycle counts describe the original manual workflow.
For the current compiler and end-to-end command see [sync validation](aur_sync.md#verification).

The test used the [Xilian-32 compact RTL](https://github.com/linbufan-create/xilian32/tree/ace86f49167e843fd26f74e86791451d58690b68)
and the rot13 3-3 AUR Git revision `874ff4b454b055c456c761ade3c6bda01f449667`.
The source-only Git workflow and the manifest workflow produced identical
client couriers. The SDK used for this run was 237696 bytes and the compiler
itself was 217340 bytes.

| Artifact | SHA-256 |
| --- | --- |
| Tang kernel | `19652e1c18caaecea47664027adf1f6e767fa41fba3629800354aff8896fafcd` |
| SDK courier | `78b9d3156fc7cd2b775f5e2094fb4e9b88c599235fa9cbff880f836e4ecbb73e` |
| rot13 source courier | `090eb1e14a28ef055079a8e020409160de28768ccd68ab64f00fe4e9b5589bf6` |
| xtcc | `d0d0536d6edaeab1b590e35bbbba32c3c056d940acd984684af7cb043ff7e5e3` |

Unicorn, GRUB/QEMU and Verilator all returned 42 from the mixed C/assembly
example, refused to overwrite an existing output and built the rot13 source
in the guest. The installed program reversed the transformation, and
`pacman -Qkk` reported one file and zero altered files. The Verilator run
completed in 1179309128 clocks including UART transfers, compilation,
installation, verification, execution and removal. This count is specific
to the testbench. An earlier run faulted during assembly on memory-form BT.
The host compiler pass now lowers this immediate-index read and
[checks the replacement](../tests/cc_lower.py) against the original.

The network-to-package test used Unicorn with a modeled ESP-AT module and
an HTTP loopback server. No physical display, SDRAM, serial line, Wi-Fi
module, SD card or FPGA timing was validated by these runs.

## Port and limits

* The compiler driver links static musl. A single contiguous XilianOS
  break allocator replaces threaded allocation. The host [i386 lowering
  pass](compiler.md) processes the compiler, its arena and musl's formatter.
  The [integer profile](aur_compact.md) uses static GS TLS and register
  XCHG. A build-time disassembly check rejects unsupported instructions
  in the compiler. Floating C expressions are rejected.
* TinyCC's ELF writer uses exclusive creation and checks buffered I/O
  failures. The object reader loops over short reads because VFS can
  stop after 4096 bytes. The i386 text address is `0x100080` to map the
  ELF header at `0x100000`. The driver resets the file type after every input.
* The [native SDK](aur_sdk.md) embeds virtual headers and links the
  [extended runtime](aur_posix.md). Full musl headers, libtcc1, dynamic
  linking, shared libraries and arbitrary build scripts are outside this
  SDK. The [sync command](aur_sync.md) supports bounded static dependencies.
* The compiler itself exceeds the 96 KiB guest pacman payload limit and
  arrives via the loader. RAMFS has 640 KiB and 64 nodes including the
  root. Compiler scratch memory also shares the 8 MiB address space with
  the kernel, mappings and application stack. Large or complex inputs may
  exhaust these limits. RAMFS is volatile.
* The repository contains the driver, bootstrap logic and tests. TinyCC
  is sourced from [d348a9a](https://github.com/TinyCC/tinycc/tree/d348a9a51d32cece842b7885d27a411436d7887b)
  under the [upstream license](https://github.com/TinyCC/tinycc/blob/d348a9a51d32cece842b7885d27a411436d7887b/COPYING).
  Keep applicable license notices, sources and relinking materials with
  any redistributed SDK, including the matching musl and compiler sources.
  No third-party binary is checked into this repository.
