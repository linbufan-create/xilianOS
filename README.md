# XilianOS 0.2

A single-task, 32-bit serial operating environment for Xilian-32 on the Tang Nano 20K.
Inspired by Cyrene.

The [kernel](kernel/main.c) runs in SDRAM on the FPGA. The [read-only FAT32 implementation](kernel/fs.c)
uses the onboard microSD slot. PowerShell handles terminal input and serial transport.
No filesystem writes, multitasking, memory isolation or execution of files from SD.

## Connect to an already programmed board

In PowerShell 7, run the following from this checkout with the correct serial port.

```powershell
pwsh -NoProfile -File scripts/boot.ps1 -Port COM4 -Attach
```

The terminal uses 562500 baud, 8N1. At an idle prompt Ctrl+C detaches. Each prompt
has a record separator (0x1E) before `xos> ` so text in a file cannot end a response.
Commands take at most 63 printable ASCII characters including the command itself.

| Command | Action |
| --- | --- |
| help | List commands |
| info | Show version and compiled hardware target |
| sd | Verify sector zero and show FAT32 partition, starting LBA and sector count |
| ls | List the root directory |
| ls /DOCS | List a directory, showing file sizes in bytes and available short aliases |
| cat /DOCS/README.TXT | Print text from a file |
| put TEXT | Replace the volatile RAM note (up to 59 characters) |
| get | Display the note |
| halt | Return to the ROM loader and close the terminal |

Each filesystem command remounts the first usable FAT32 primary partition
(MBR type 0x0B or 0x0C), or a FAT32 volume directly at LBA 0. Use an SDHC/SDXC
card with 512-byte sectors. GPT, extended partitions, exFAT and NTFS are unsupported.
Paths start at root. Spaces in a path are literal, with no surrounding quotes.
Use a short alias if a long name does not fit. Non-ASCII characters display as
question marks. Output normalizes newlines and replaces control bytes except tabs.
The console shows at most 128 entries or 8192 bytes of file data per command.
A 256-sector read budget bounds work on damaged media. A budget overrun reports a read error.

## Build and upload

Use PowerShell 7, NASM, Clang, GNU objcopy/objdump and LLD (or Windows rust-lld).
Use [Xilian-32 at bbb75fb](https://github.com/linbufan-create/xilian32/tree/bbb75fb45aaaa21bdb29ac97f9669230d28ef9dd).
Scripts default to C:\Tools\x86_cpu_from_scratch. Pass -Hardware with a different checkout if needed.
The first build downloads [FatFs R0.16 by ChaN](https://elm-chan.org/fsw/ff/) into
build/ff16.zip. [The preparation script](scripts/fatfs.ps1) checks SHA-256 before extracting,
retains upstream notices, enables read-only long filename support with CP437 and keeps
one cluster count division from becoming an unsupported BSF instruction on the compact CPU.
Keep the archive for offline rebuilds. See [LICENSE](LICENSE) and the dependency notices.

```powershell
pwsh -NoProfile -File scripts/build.ps1
```

The output is build/XilianOS.bin. At XL32 READY use the following to build,
upload a temporary kernel, then open the console.

```powershell
pwsh -NoProfile -File scripts/boot.ps1 -Port COM4
```

## Standalone startup

With Gowin installed, run from the OS checkout to build an FPGA bitstream.

```powershell
pwsh -NoProfile -File C:/Tools/x86_cpu_from_scratch/scripts/build_tn20.ps1 -BootImage ./build/XilianOS.bin
```

See the [board guide](https://github.com/linbufan-create/xilian32/blob/bbb75fb45aaaa21bdb29ac97f9669230d28ef9dd/docs/tn20_sd.md).
Test the generated .fs using SRAM Program first. External flash programming replaces
the board startup image. On reset the FPGA ROM copies the embedded image from pROM
to SDRAM, checks CRC16, and enters at 0x2000 with ESP at 0x800000. The SDK clears
BSS before main. No card or computer is required for the console to start.
A halt or guest fault leaves the serial loader available until reset.

## Board checks

On a running kernel with a card inserted, run the first test. Omit -Attach at
XL32 READY to upload first. Omit -CheckSD to skip physical media. The test
overwrites the RAM note, checks shell behavior and returns to XL32 READY.
The second test uploads a separate kernel using a synthetic disk in place of SPI.

```powershell
pwsh -NoProfile -File scripts/boot.ps1 -Port COM4 -Attach -Test -CheckSD
pwsh -NoProfile -File tests/board.ps1 -Port COM4
```

[The fixture](tests/fixture.c) exercises a second primary partition, a fragmented
file with CRLF across clusters, prompt-like text, control bytes, an empty file,
a missing path and an injected sector failure. Both tests finish in the loader.
Reset to run the embedded kernel again.
