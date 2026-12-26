# Tang Nano 20K SD boot checks

**[English](#tang-nano-20k-sd-boot-checks) | [中文](#tang-nano-20k-sd-启动检查)**

---

## Tang Nano 20K SD boot checks (English)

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

---

## Tang Nano 20K SD 启动检查 (中文)

在 GW2AR-18C (8 MiB SDRAM) 上使用 Xilian-32 精简核 (硬件版本 2a6cec4) 的本地开发检查。测试使用临时 Gowin SRAM 配置，带 -SdWrite 和 -BootImage build/stage1.bin。未执行永久闪存编程。这些结果描述的是此构建和此卡，不是独立的发布签核。

| 工件 | 字节数 | SHA-256 |
| --- | ---: | --- |
| stage1.bin | 8502 | 30D84882D84FCBB2B872CDE178F20E0C907912DFB5B65BF1FDACDC87F40A4912 |
| XilianOS.bin | 37918 | 7D4EC4FD9961DB6B731AD7D5EB9FEA38D966442FEE6D840F3A0C10D0A27006EA |
| XOSBOOT.BIN | 37934 | D0841C3E6FDE9D63EA2AE4647B1FB9D36FCA0E20CB514AC89704B8838DC78B8B |

- 原始只读 SD SPI 仿真和新的 CMD24 命令保护仿真均通过。Gowin 报告零个建立/保持违例端点。通用时钟路由的 PR1014 仍然存在。外部时序未签核。
- 无启动文件时，第一级返回 XL32 READY。tests/board.ps1 中的应用程序测试随后在实际 FPGA 上针对合成磁盘通过。
- 在 MBR FAT32 卡上，save 命令创建了 XOSTEST.TXT。更改源文件后再次保存返回 Already exists。重新打开得到原始测试字符串。安装程序报告 XOSBOOT.BIN VERIFIED。
- 两次独立的 SRAM 配置各产生以下启动序列，无需通过 UART 发送内核。这不是冷启动电源循环测试。第一次完成了 scripts/boot.ps1 -Attach -Test -CheckSD。第二次重新打开了持久化的测试文件并显示空 RAMFS。

```text
XL32 RUN
XOS SD BOOT
XOS1 CRC OK bytes=37918
XilianOS 0.3-dev
Type help for commands.
```

- 主机检查通过：ELF 加载、RAMFS 容量、畸形 XOS1 负载以及合成磁盘上 78 次注入的写入失败。此模型中失败的写入保持其扇区不变。物理扇区更新期间的掉电、介质移除和其他卡几何未测试。
