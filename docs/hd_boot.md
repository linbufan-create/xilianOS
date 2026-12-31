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
Each NOR slot has 128 KiB including a 16-byte XOS1 header. Length, load
address and payload CRC32 are checked before handoff. A crash after
handoff cannot trigger fallback. Use trusted images and media.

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

The first bitstream is an **SRAM-only installer**. Never store it at
offset zero. The second is the **boot configuration**. Inspect the timing
and memory reports before programming. The wide profile allows 12 KiB
for the embedded stage. The OS build also produces `build/XOSHD.BIN`,
an exact copy of the local XOS1 artifact. The local build filename
`build/XOSBOOT.BIN` does not select the on-card name.

## One-time provisioning

Keep a verified boot bitstream backup, the old A and B kernels and a
backup of important card contents. Check that NOR C is available on this
board. Ensure stable power. A loss of power can leave C partially written,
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
