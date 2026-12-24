# XilianOS

A minimal single-task, 32-bit serial operating environment for Xilian-32 on the Tang Nano 20K.
Inspired by Cyrene.

The XL33 ROM loader verifies the image in SDRAM and enters at 0x2000 with ESP at
0x800000. The SDK startup clears BSS and calls [the console kernel](kernel/main.c).
Commands execute on the FPGA. PowerShell provides the serial transport and line editing.
This first version has no process isolation, scheduler, filesystem or autonomous SD boot.

## Boot from Windows

Use PowerShell 7, NASM, Clang, GNU objcopy/objdump and LLD (or Windows rust-lld).
Use the [Xilian-32 SDK and hardware at 30c22b6](https://github.com/linbufan-create/xilian32/tree/30c22b60089eb58e130c1ef39540a6e784b70668).
The scripts default to C:\Tools\x86_cpu_from_scratch. Pass -Hardware with the path to another checkout if needed.

1. Follow the [board instructions](https://github.com/linbufan-create/xilian32/blob/30c22b60089eb58e130c1ef39540a6e784b70668/docs/tn20_sd.md) to build with -SdCard and load the bitstream into FPGA SRAM. Skip the standalone SD demo.
2. With the board waiting at XL32 READY, run the following from the OS checkout. Substitute your serial port.

```powershell
pwsh -NoProfile -File scripts/boot.ps1 -Port COM4
```

This builds build/XilianOS.bin, uploads it at 562500 baud and opens the console.
For a build alone, run `pwsh -NoProfile -File scripts/build.ps1`.
At an idle prompt, Ctrl+C disconnects the host. Reconnect to a running kernel with
`pwsh -NoProfile -File scripts/boot.ps1 -Port COM4 -Attach`.
SRAM configuration and OS state are volatile. Repeat the board setup after power loss.

| Command | Action |
| --- | --- |
| help | List commands |
| info | Display the compiled target and version |
| put TEXT | Replace the single volatile note, up to 59 printable ASCII characters |
| get | Display the note |
| sd | Initialize SDHC/SDXC and verify sector zero by CRC16 without printing its contents |
| halt | Return to the ROM loader and close the terminal |

## Board smoke test

From XL32 READY run the following with a card inserted, or omit -CheckSD to skip the card test.

```powershell
pwsh -NoProfile -File scripts/boot.ps1 -Port COM4 -Test -CheckSD
```

The test checks identity, help, initial BSS state, note storage, line overflow,
backspace, prompt-like text, unknown commands, optional SD read and return to ROM.
Success prints XILIANOS BOOT PASS. The test replaces the RAM note and halts the kernel.

See [LICENSE](LICENSE). Hardware and SDK sources remain in their own repository.
