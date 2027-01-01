# 1080p desktop boot on Tang Nano 20K

Use the [HD hardware branch](https://github.com/linbufan-create/xilian32/tree/feat/hd-scanout)
with this kernel. The FPGA configuration contains the read-only NOR
controller, the UART loader and a [small boot stage](../boot/spi_hd.c).
The desktop runs in SDRAM. The [GUI](desktop.md#wide-desktop) uses a
separate indexed display plane. The keyboard and optional pointer input
come from the PC over USB serial.

The optional [AUR environment](xenv.md) loads **after** the selected kernel
starts. `scripts/build_hd.ps1 -RestoreEnv 0001` prepares the HD kernel for
that slot. The ROM, boot source order and recovery keys stay unchanged.

## Power-on behavior

| Storage | Contents | Selection |
| --- | --- | --- |
| NOR from 0x000000 | FPGA configuration, loader and boot stage | Loaded by the FPGA |
| NOR 0x440000 to 0x45FFFF | C, HD desktop | Default |
| NOR 0x420000 to 0x43FFFF | B, earlier desktop | B |
| NOR 0x400000 to 0x41FFFF | A, recovery kernel | A |
| FAT32 root | XOSHD.BIN, then XOSBOOT.BIN | S |
| USB UART | XL32 READY | U |

The [selector](../boot/hd_image.h) checks the JEDEC ID and tries C, B,
A and SD in that order. If none is usable the serial ROM takes over.
Each physical slot has 128 KiB. A and B accept plain XOS1 only. C also
accepts a compressed XLC1 copy. All paths check the final XOS1 length,
load address and payload CRC32 before handoff. A crash after handoff
cannot trigger fallback. Use trusted images and media.

With the boot banner visible, send one uppercase key at 562500 baud,
8N1. Forced A or B returns to UART on a failed check. Forced SD tries
both filenames. The HD kernel's `sdboot` command follows the same SD
order on wide hardware. Older configurations keep the original filename.
The following example reloads the installed configuration, clearing
volatile state. Replace COM4 with the board's data port.

```powershell
pwsh -NoProfile -File scripts/select_boot.ps1 -Port COM4 -Reconfigure -Source SD -TimeoutSeconds 120
pwsh -NoProfile -File scripts/boot.ps1 -Port COM4 -Attach -Desktop GUI -Mirror
```

Other selection values are `Auto`, `DesktopB`, `Recovery` and `UART`.
Omit `-Reconfigure` to listen before a manual reload. Use one UART
client at a time. At the menu select 1 for TUI, 2 for GUI or 3 for shell.

## Kernels larger than 128 KiB

The [HD build](../scripts/build_hd.ps1) keeps `build/XOSHD.BIN` and the
SD provisioner in plain XOS1 format. It independently produces
`build/slot_c.bin` for the NOR probe and blank-slot installer.

- At or below 131072 bytes including the XOS1 header, both copies
  are byte-identical and work with the original C reader.
- Above that size, the [packer](../scripts/flash_pack.py) uses the same
  WSL Ubuntu Python 3 and liblz4 as the embedded build. It round-trips
  the whole XOS1 file through LZ4 and adds a 16-byte XLC1 header.
  Only the new HD stage can read compressed C. A previous stage will
  reject it and continue to the older boot sources.
- The flat payload limit is 196608 bytes. The build also checks the
  linked kernel including BSS ends by 0x40000. Code growth and static
  allocations share this budget. If XLC1 still exceeds the slot, the HD
  build stops. Use the plain SD path and select S. Do not use leftover
  probe or installer binaries after a failed build.

The XLC1 header is little-endian `<4sIII`. It holds the magic, decoded
XOS1 file length including the inner header, raw LZ4 block length and
IEEE CRC32 of that block. The [reader](../boot/hd_packed.h) bounds both
lengths, checks the outer CRC, decodes exactly one block and checks the
inner XOS1 image. The installer and probe perform the same validation.
Checksums detect damage but do not authenticate software.

Cold boot decodes into 0x40000..0x7000f at most. The A backup at 0x80000
survives a failed C decode, including a late inner CRC error. The compressed
input starts at 0xa0000. Only after selection succeeds does the handoff
stub replace the backup. During a running session, `sdboot` uses 0x100000
instead, keeping a rejected large file clear of RAMFS at 0x60000. The
desktop also borrows the idle app area for its canvas and sky cache and
releases them before launching an app or reloading a kernel. The ELF
staging area, framebuffer shadow and RAMFS capacity are unchanged.

## Build and exercise without writing media

Run in the OS checkout with PowerShell 7. Set the hardware path to the
matching checkout. Save the bitstreams from the distinct build directories.

```powershell
$hw = '../x86_cpu_from_scratch'
pwsh -NoProfile -File scripts/build_hd.ps1 -Hardware $hw
pwsh -NoProfile -File tests/spi_hd.ps1
pwsh -NoProfile -File tests/install_hd.ps1
pwsh -NoProfile -File tests/publish.ps1
pwsh -NoProfile -File tests/ui.ps1
pwsh -NoProfile -File tests/mirror.ps1 -Wide -Hardware $hw
pwsh -NoProfile -File "$hw/scripts/run_flash_reader.ps1"
pwsh -NoProfile -File "$hw/scripts/run_slot_installer.ps1"
pwsh -NoProfile -File "$hw/scripts/build_tn20.ps1" -SlotInstaller -DesktopSlot
pwsh -NoProfile -File "$hw/scripts/build_tn20.ps1" -Video -VideoMode 1080p30 -WideDesktop -SdWrite -FlashReader -DesktopSlot -BootImage ./build/spi_hd.bin
```

To include GS TLS, register bit operations and COM2 in the boot configuration,
append `-GsTls -RegBitOps -Uart2` to the final hardware build command. The
[COM2 pin assignment](https://github.com/linbufan-create/xilian32/blob/feat/hd-scanout/docs/tn20_uart2.md)
uses P73 and P74. Recheck resource use and timing for the selected options.

The first bitstream is an **SRAM-only installer**. Never store it at
offset zero. The second is the **boot configuration**. Inspect the timing
and memory reports before programming. The wide profile allows 12 KiB
for the embedded stage. The HD ROM uses a read-only FatFs subset without
long names, directory enumeration or seeks. Keep the standard 8.3 entries
`XOSHD.BIN` and `XOSBOOT.BIN` at the root. A long-name alias alone does not
work in this ROM. The running kernel retains the full filesystem settings.
The OS build also produces `build/XOSHD.BIN`,
an exact copy of the local XOS1 artifact. The local build filename
`build/XOSBOOT.BIN` does not select the on-card name.

For a large development image, retain symbols in the embedded ELF
programs. Use a Python environment with Unicorn for the guest tests. Run
the RTL option with Verilator and the Xilian32 checkout in the adjacent
`x86_cpu_from_scratch` directory. These tests expect a manual-start build
without `-RestoreEnv`. Both Python tests require assertions. Run without
`-O` or `-OO` and leave `PYTHONOPTIMIZE` unset in both Windows and WSL.

```powershell
pwsh -NoProfile -File scripts/build_hd.ps1 -KeepAppSymbols
wsl -d Ubuntu --exec python3 -B tests/hd_pack.py
pwsh -NoProfile -File tests/spi_hd.ps1
pwsh -NoProfile -File tests/install_hd.ps1
python -B tests/hd_boot_i386.py --require-large --rtl
```

The selector test includes 192 KiB synthetic payloads, a completely full
slot and damaged inputs. Run the guest test on the complete HD build
directory. It compares `XilianOS.bin` with the payload of `XOSHD.BIN` and
requires the local `XOSBOOT.BIN` to match the entire HD file. This catches
stale artifacts after a separate UART or SD build. The files on a physical
SD card may still contain different kernels. The test also checks that
the probe and installer contain the current slot bytes and that the SD
provisioner contains the plain XOSHD.BIN. It checks each guest's success
message outside the payload to catch accidentally swapped binaries.
These checks detect mixed builds and do not authenticate the guest code.
The test then boots through C and SD, verifies every byte at kernel entry
and exercises serial recovery and failed warm reload. To test automatic
NOR fallback, it corrupts the final byte of C and recomputes the outer
CRC for XLC1. Before the second pair read, it checks the complete damaged
image in SDRAM and the saved A slot. The stage must select B when both
backups are valid and A when B also fails CRC. These two cases use
distinct synthetic XOS1 payloads. The test verifies the copied bytes and
executes their entry HLT without accessing the simulated SD card.

In `retry-A`, the first read of A stalls for 1024 polls with one byte
still missing. The test checks that a marker in that byte survives the
failed C load. The second pair read must replace it and restore all of A.
When B also fails CRC, the test compares the full backup and the rejected
B in SDRAM before the handoff code takes over the backup area. It then
checks that A reaches its entry point without an SD read.

The `partial-B` case models an interrupted C installation. Only the first
256-byte page is present, including the intact length and CRC fields.
All later bytes read as `0xff`. The test checks that the stage reads the
declared length, preserves A and boots B without SD access. For raw
XOS1 it compares the rejected bytes in SDRAM. For XLC1 it checks the
compressed input and verifies that the entire output buffer still holds
its initial pattern when the second A/B read begins.

The guest test also delays the final stored byte of a valid C image.
After 1023 busy responses, the next poll must read that byte and boot
C. After 1024 busy responses, the stage must close the reader without
consuming the byte and boot B. Both cases use the same slot contents
and check the read length before any erased padding.

With a valid C and no key pressed, the model changes just the JEDEC
capacity byte from 0x17 to 0x16. The guest must consume all three ID
bytes, stop the reader and skip all NOR slots. The test checks the
complete XOSHD.BIN sector chain, the kernel bytes at entry and the
responses to `info` and `halt` after automatic SD fallback.

For forced A and B boots, the model supplies the key on the last of
256 UART polls during the first A read. It checks the exact read length
and verifies the selected payload at entry. A separate run corrupts
the last payload byte of the chosen slot. Even with the other slot, C
and SD intact, the stage must halt for UART recovery without handing
off, reading C or accessing SD.

With both SD files present, the test corrupts the last byte of XOSHD.BIN.
It checks that the ROM reads the entire XOSBOOT.BIN chain and starts
the recovery kernel. The `sd-short-recovery` case uses a separate
513-byte recovery payload spanning two sectors with its XOS1 header.
The test checks that the rejected image's tail remains in staging and
fills the corresponding destination with the inverse of those bytes.
The handoff must copy exactly 513 bytes, preserve that guard and reach
the recovery entry HLT. When both files fail CRC under forced SD boot,
the stage must halt for UART recovery without handing off or writing to
the card.

The `sd-size-limit` case puts a 196609-byte payload in XOSHD.BIN and
a 196608-byte payload in XOSBOOT.BIN. Both have correct XOS1 checksums
and occupy 385 sectors each. The first file must fail on its FAT byte
count before any data sector is read or staging memory changes. The test
then requires the complete recovery sector chain, checks the payload at
entry and verifies the next byte stays intact in both memory regions.

The `auto-all-bad` case sends no key. It corrupts the payloads of all
three NOR slots and both SD files while keeping the headers readable.
For XLC1 it recomputes the outer CRC so the stage must decode C first.
The test checks NOR read lengths and closure before the first SD command,
the two full SD data chains in order, and the final halt in the boot
stage. It stops before the serial ROM accepts a new upload.

The optional RTL run
checks the compact CPU with recorded NOR port operations. It does not
exercise physical Flash timing.

## One-time provisioning

Keep a verified boot bitstream backup, the old A and B kernels and a
backup of important card contents. Check that NOR C is available on this
board. A populated C cannot be upgraded with this blank-only installer.
For a compressed image keep the matching new boot stage and C probe together.
The FPGA bitstream carries the stage only. The kernel is stored separately. Ensure stable power. A loss of power can leave C partially written,
damage the FAT volume or interrupt FPGA configuration programming.

1. Check the board and verify the existing configuration with the matching
   Gowin FS. Compare existing A and B with their original [paired
   probe](spi_boot.md#pair-layout-for-the-cyrene-desktop). The paired
   probe must have been built for those images.
2. With SD writes enabled and the board at `XL32 READY`, use the
   [HD provisioner](../boot/provision_hd.c) from this build. It uses
   create-only FAT32 publication, reopens the new file and checks every
   byte. Require `XOSHD.BIN VERIFIED`. If the name already exists, stop.
3. Load the boot FS in SRAM, select U, and run the read-only C probe.
   Require `HD C EMPTY 131072`. An exact match needs no write. On a
   mismatch stop. Load the isolated C installer FS in SRAM only and
   check the blank slot again.
4. Only on a confirmed empty slot use the matching [installer](../boot/install_hd.c).
   The guest checks ID, the dedicated 0xB4 signature, busy and write-enable
   flags, the local image and every byte of C before programming. Require
   `HD INSTALL MATCH 131072`, including the unused tail. There is no
   erase or resume. Do not retry after an uncertain write.
5. Load the boot FS in SRAM again. Check `SPI C XOS1 CRC OK`, the byte
   count and the kernel prompt. Recheck A, B and C. Reverify the original
   boot FS. Program **only** the boot FS with Gowin external Flash FS
   erase/program/verify at zero, with its range below 0x400000. Avoid
   bulk erase and raw C Bin programming. Reload, check the startup source,
   SD and UART paths, and compare all kernel slots again.

For each UART guest above, at the appropriate step substitute
`provision_hd.bin`, `spi_hd_slot.bin` or `install_hd.bin`. This example
only reads the C slot.

```powershell
pwsh -NoProfile -File "$hw/scripts/send_tn20.ps1" -Port COM4 -Mode32 -File build/spi_hd_slot.bin -WaitForHalt -TimeoutSeconds 600
```
