# Booting XilianOS from a separate NOR slot

Use the [matching Xilian-32 branch](https://github.com/linbufan-create/xilian32/tree/feat/spi-kernel-boot)
on Tang Nano 20K. The [port layout](https://github.com/linbufan-create/xilian32/blob/feat/spi-kernel-boot/docs/tn20_spi.md)
is specific to the compact loader. The boot stage accepts JEDEC ID 0x0B4017.
The 8 MiB configuration Flash contains two independent objects.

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

## Build without touching the board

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

## Provision a blank slot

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

## Recovery

Use `scripts/boot.ps1 -Port COM4 -Attach` to connect. The `sdboot` command
starts a trusted SD kernel and discards the current RAM session. Use `halt`
to return to the serial ROM. Run `scripts/boot.ps1 -Port COM4` without
`-Attach` to upload a temporary kernel. Neither action edits the NOR slot.
If the FPGA configuration itself is lost, use JTAG and a known-good FS file.
