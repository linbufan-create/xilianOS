# Tang Nano 20K SD boot checks

Local development checks on a GW2AR-18C with 8 MiB SDRAM and the Xilian-32
compact core at hardware revision 2a6cec4. The test used a temporary
Gowin SRAM configuration with -SdWrite and -BootImage build/stage1.bin.
No permanent flash programming was performed. These results describe this
build and card, not an independent release sign-off.

| Artifact | Bytes | SHA-256 |
| --- | ---: | --- |
| stage1.bin | 8502 | 30D84882D84FCBB2B872CDE178F20E0C907912DFB5B65BF1FDACDC87F40A4912 |
| XilianOS.bin | 37918 | 7D4EC4FD9961DB6B731AD7D5EB9FEA38D966442FEE6D840F3A0C10D0A27006EA |
| XOSBOOT.BIN | 37934 | D0841C3E6FDE9D63EA2AE4647B1FB9D36FCA0E20CB514AC89704B8838DC78B8B |

- The original read-only SD SPI simulation and the new CMD24 command guard
  simulation passed. Gowin reported zero setup and hold violating endpoints.
  PR1014 for generic clock routing remains. External timing was not signed off.
- With no boot file, stage 1 returned to XL32 READY. The application tests in
  tests/board.ps1 then passed against a synthetic disk on the actual FPGA.
- On an MBR FAT32 card the save command created XOSTEST.TXT. Changing the
  source and saving again returned Already exists. Reopening yielded the
  original test string. The installer reported XOSBOOT.BIN VERIFIED.
- Two independent SRAM configurations each produced the following boot
  sequence without sending a kernel through the UART. This is not a cold
  power-cycle test. The first completed scripts/boot.ps1 -Attach -Test -CheckSD.
  The second reopened the persisted test file and showed an empty RAMFS.

```text
XL32 RUN
XOS SD BOOT
XOS1 CRC OK bytes=37918
XilianOS 0.3-dev
Type help for commands.
```

- Host checks passed for ELF loading, RAMFS capacity, malformed XOS1 payloads
  and 78 injected write failures on a synthetic disk. A failed write in this
  model leaves its sector unchanged. Power loss during a physical sector
  update, media removal and other card geometries were not tested.
