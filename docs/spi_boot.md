# Booting XilianOS from a separate NOR slot

Use the [matching Xilian-32 branch](https://github.com/linbufan-create/xilian32/tree/feat/spi-recovery-pair)
on Tang Nano 20K. The [port layout](https://github.com/linbufan-create/xilian32/blob/feat/spi-recovery-pair/docs/tn20_spi.md)
is specific to the compact loader. The boot stage accepts JEDEC ID 0x0B4017.
The same 8 MiB chip holds the configuration and a dedicated kernel area.
Choose either the original single image or the recovery pair. The runtime
hardware can only read NOR. Only the separate SRAM installers can program
blank space. Neither installer has an erase command.

## Single-image layout

| Offset | Contents |
| --- | --- |
| 0x000000 | FPGA bitstream, XL33 loader and [first stage](../boot/spi_stage.c) |
| 0x400000 | Raw `build/XOSBOOT.BIN` in an otherwise erased 256 KiB slot |

The [loader](../boot/spi_image.h) checks the XOS1 magic, load address
0x2000 and payload length before reading the payload. The limit is 192 KiB
plus the 16-byte header. The kernel and its BSS must fit below 0x40000.
The [CRC32 check](../boot/image.h) covers the entire payload. CRC detects
corruption but provides no authentication. Only use trusted images and cards.

On success the existing SD handoff copies the checked kernel from the staging
buffer at 0x40000 to 0x2000 using code at 0x80000. On timeout, missing hardware,
unsupported ID or invalid image, the stage tries the FAT32 root file
`/XOSBOOT.BIN`. If both fail it returns to `XL32 READY` on USB serial.
The two media can hold different versions. There is no automatic failover
after a valid kernel has taken control.

## Build a single image without touching the board

Run from XilianOS with both feature branches checked out. The default sibling
directory for the hardware checkout is shown below. Use the same OS build for
all guests and the bitstream.

```powershell
$hw = 'C:/Tools/x86_cpu_from_scratch'
pwsh -NoProfile -File scripts/build_spi.ps1 -Hardware $hw
pwsh -NoProfile -File tests/spi_image.ps1
pwsh -NoProfile -File tests/publish.ps1
pwsh -NoProfile -File "$hw/scripts/build_tn20.ps1" -SlotInstaller
pwsh -NoProfile -File "$hw/scripts/build_tn20.ps1" -Video -SdWrite -FlashReader -BootImage ./build/spi_stage.bin
```

Save the two generated FS paths separately. The first is the **temporary
installer**. The second is the **permanent boot configuration**. Check
timing and resources for each. The separate slot avoids storing the kernel
in BSRAM. The older embedded and SD-only builds remain available.

## Provision a blank single-image slot

1. Preserve a verified copy of the previous configuration. Check the board,
   Flash ID and memory map. Reserve 0x400000 through 0x43FFFF exclusively for
   this image. Stop if the configuration overlaps it or its ownership is unknown.
2. Load the installer into **SRAM only**. At `XL32 READY`, inspect the slot
   with the read-only [probe](../tests/spi_slot.c). Substitute your USB port.

   ```powershell
   pwsh -NoProfile -File "$hw/scripts/send_tn20.ps1" -Port COM4 -Mode32 -File ./build/spi_slot.bin -WaitForHalt -TimeoutSeconds 180
   ```

3. Only for `SPI SLOT EMPTY 262144`, run the [installer guest](../boot/install_spi.c)
   below. It independently repeats the blank check, programs 256-byte pages
   and compares all 262,144 bytes, including erased padding. Keep power stable.
   Require `INSTALL MATCH 262144`. A normal ROM return alone does not prove success.

   ```powershell
   pwsh -NoProfile -File "$hw/scripts/send_tn20.ps1" -Port COM4 -Mode32 -File ./build/install_spi.bin -WaitForHalt -TimeoutSeconds 300
   ```

4. For `SPI SLOT MATCH 262144`, skip installation. For any other occupied or
   partial slot, stop. This installer cannot erase or update an existing image.
   Avoid bulk erase and raw C Bin programming. On the tested setup the latter
   failed verification and made the old configuration unbootable even though
   a nonzero offset was specified. A verified FS copy was needed for recovery.
5. Reverify the previous configuration. Test the boot FS in SRAM, looking for
   `SPI XOS1 CRC OK` and the expected byte count, followed by `xos>`.
   The shell prompt alone could mean SD fallback. After a successful test,
   use the Gowin external Flash FS erase/program/verify operation at zero
   for the **boot FS only**. Check the logged address range and success
   message. Reconfigure from Flash and repeat the slot probe after `halt`.
   Reload from Flash again to resume the system.

## Pair layout for the Cyrene desktop

A pair uses the same 256 KiB window. The [paired stage](../boot/spi_pair.c)
is embedded in the FPGA configuration at zero. Each half can contain one
XOS1 file up to 131,072 bytes including its header. The maximum payload is
131,056 bytes. SD boot and single-image SPI retain the 192 KiB payload limit.

| Half | Inclusive NOR range | Role |
| --- | --- | --- |
| A | 0x400000 to 0x41FFFF | Verified recovery kernel |
| B | 0x420000 to 0x43FFFF | Preferred desktop kernel |

The [selector](../boot/pair_image.h) stages A in SDRAM at 0x60000 and reads
B at 0x40000. It checks each candidate before use. Normally B runs first.
If B is absent, malformed, truncated or has a bad CRC, A is checked and
copied to 0x40000. If both fail validation the board tries SD, then returns
to USB serial. Reading the first half also provides a nonblocking serial
selection window. A crash after handoff cannot trigger an automatic rollback.

### Selecting a boot target

Use uppercase A for recovery, S for SD or U for the serial ROM after
`XOS SPI PAIR` appears during a reload. Send just the letter at 562500 baud,
8N1. The [selection script](../scripts/select_boot.ps1) can do this while
listening for a reload. Use one serial client at a time. The keys belong to
the boot stage. The desktop uses a separate [keyboard bridge](desktop.md).

```powershell
# Wait for a configuration reload with the USB cable connected.
pwsh -NoProfile -File scripts/select_boot.ps1 -Port COM4 -Source Recovery
# Or explicitly reload the FPGA through Gowin Programmer. Clears SDRAM.
# Supply -Programmer if the CLI is outside PATH and the default Gowin Education install.
pwsh -NoProfile -File scripts/select_boot.ps1 -Port COM4 -Reconfigure -Source SD
pwsh -NoProfile -File scripts/select_boot.ps1 -Port COM4 -Reconfigure -Source UART
pwsh -NoProfile -File scripts/select_boot.ps1 -Port COM4 -Reconfigure -Source Auto
```

Check the boot transcript. A forced recovery that fails validation returns
to UART. A forced SD boot with a missing or invalid file also returns to UART.
Auto reports whichever target actually ran. Use `boot.ps1 -Attach -Desktop Menu`
with the appropriate port after the desktop kernel starts.

### Installing into blank B

Use this path only when A is already installed and tested, both halves are
reserved, and the rest of the slot is erased. Keep the exact original A file
in a separate directory, outside the top-level build output files. Retain the verified old FS.
Do not substitute a newly built recovery file solely because it has the same
version string. The guest compares actual bytes.

```powershell
$hw = 'C:/Tools/x86_cpu_from_scratch'
pwsh -NoProfile -File scripts/build_spi.ps1 -Hardware $hw -RecoveryImage ../recovery/XOSBOOT.BIN
pwsh -NoProfile -File tests/spi_pair.ps1
pwsh -NoProfile -File "$hw/scripts/run_slot_installer.ps1"
pwsh -NoProfile -File "$hw/scripts/build_tn20.ps1" -SlotInstaller -UpperSlot
pwsh -NoProfile -File "$hw/scripts/build_tn20.ps1" -Video -SdWrite -FlashReader -BootImage ./build/spi_pair.bin
```

The build creates separate FS files for the upper-only installer and the
read-only boot configuration. Inspect the timing report for each. Test the
boot configuration in SRAM with B blank and verify A starts. Return to UART.
Run the [read-only probe](../tests/spi_pair_slot.c) before installing.

```powershell
pwsh -NoProfile -File "$hw/scripts/send_tn20.ps1" -Port COM4 -Mode32 -File build/spi_pair_slot.bin -WaitForHalt -TimeoutSeconds 300
```

Only for `PAIR A MATCH B EMPTY`, load the **upper-only installer FS into SRAM**
and repeat the probe. Require the same result. With stable power, send the
[matching installer](../boot/install_pair.c). This is the step that writes B.

```powershell
pwsh -NoProfile -File "$hw/scripts/send_tn20.ps1" -Port COM4 -Mode32 -File build/install_pair.bin -WaitForHalt -TimeoutSeconds 300
```

Require `PAIR INSTALL MATCH 262144`. The installer checks its hardware
signature and both complete half-slots before and after programming. It
cannot overwrite an occupied B or erase a partial image. On any mismatch,
stop and keep using A. If the probe already reports `PAIR SLOT MATCH 262144`,
skip installation. Reverify the previous FS and test automatic startup of B
with the read-only configuration in SRAM. Only then program that **boot FS**
at zero as for the single-image layout. Reconfigure and check B, A, SD and
UART. Use the probe again through UART and reload the preferred kernel.

The [host test](../tests/spi_pair.c) uses simulated ports, including partial
writes at page boundaries, CRC failures, timeouts and incorrect installer IDs.
It does not model torn bits inside a page or replace a physical power-cycle test.

## Recovery

Use `scripts/boot.ps1 -Port COM4 -Attach` to connect. The `sdboot` command
starts a trusted SD kernel and discards the current RAM session. Use `halt`
to return to the serial ROM. Run `scripts/boot.ps1 -Port COM4` without
`-Attach` to upload a temporary kernel. Neither action edits the NOR slot.
If the FPGA configuration itself is lost, use JTAG and a known-good FS file.

## Tang Nano 20K checks

The paired build was exercised on the GW2AR-18C with the 0x0B4017 NOR.
The [configuration measurements](https://github.com/linbufan-create/xilian32/blob/feat/spi-recovery-pair/docs/tn20_spi.md#tang-nano-20k-bring-up)
refer to the same boot FS. Sizes below are kernel payloads before XOS1 framing.

| Test | Observed result |
| --- | --- |
| Paired configuration in SRAM with B empty | A started, 73,888 bytes |
| Verified boot FS at zero, JTAG reload without input | B started, 88,204 bytes, `UI Menu TUI` |
| Force A, then run `sdboot` | Recovery started, then SD kernel, 37,918 bytes |
| Force S | FAT32 root image booted, 37,918 bytes |
| Force U | `XL32 READY`, successful raw kernel upload, IDT and i386 memory probes |
| UART read-only slot probe after Flash programming | `PAIR SLOT MATCH 262144` |
| Host test with the installed payload | 345 page boundaries, bad headers and CRCs, read timeouts and write guards |

The file hashes below include XOS1 headers. The full slot includes 0xFF padding
at the end of each half. The probe checks byte equality, independently of the
CRC used by the boot selector.

| Artifact | SHA-256 |
| --- | --- |
| A | `29940ac9f2e989aa5af9392b7c9b3623a88523041f9cf6640fd392c586f05b2c` |
| B | `4a2ab9295c9792284524f5a40ab1e4ce65b497e98415cb69a1e4fbc235953f69` |
| Full slot | `af632dee19b79b82dc716633626775fc76e4197bd70f7fa1b820c0286570c43f` |

On B the [UI regression](../tests/ui_board.ps1) compared a full home redraw
with incremental selection changes. All 19,200 framebuffer bytes matched.
[Menu, TUI and GUI snapshots](desktop.md) replayed from the permanent boot
matched the documented PNGs. The serial tests used reconfiguration from Flash.
They did not remove power or check a physical monitor. The SD paths only read
the card during these tests.
