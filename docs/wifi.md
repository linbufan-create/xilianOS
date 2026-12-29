# XilianOS on Tang Nano 20K | COM2 and ESP-AT

Select the shell (3) at the desktop menu. The full Tang kernel and
the regular shell-only build support these foreground diagnostics.
The PC target and C2 recovery image omit them. The kernel leaves COM2
alone until a command runs.

| Shell command | Transaction | Required hardware |
| --- | --- | --- |
| `wifi loop` | Internal 16550 loopback of 55 AA 00 FF (hex), with TX idle | COM2 only |
| `wifi probe` | Send `AT` with CR/LF and require a complete `OK` line | ESP-AT peer |
| `wifi status` | Read the station state with `AT+CWSTATE?` | ESP-AT peer |
| `wifi ip` | Read the IPv4 field of `AT+CIPSTA?` | ESP-AT peer |

A successful probe confirms a command round trip. A static address
can exist while disconnected. Check the station state separately. These
commands do not join networks, change ESP settings, implement sockets or
download packages. Do not enter credentials into the shell. Only fixed
queries are sent. The kernel prints a state label or a validated IPv4
address, never the SSID or raw reply.

## Setup

Use a [Xilian32 COM2 build](https://github.com/linbufan-create/xilian32/blob/ace86f4/docs/tn20_uart2.md)
with `-Uart2`. The normal console stays on COM1. See [HD boot](hd_boot.md)
for the separate FPGA and kernel images. Rebuilding the kernel alone
cannot enable missing pins.

For XEB-01A R0.3 DIY on V3923, use the isolated adapter and its independent
supplies. Wire host TX P73 (J6.1) through the TX path to ESP GPIO6 and
return ESP GPIO7 through the RX path to P74 (J6.2). Confirm pin labels
and 3.3 V logic before connecting. Power down both sides to fit the two
horizontal links. Leave optional SPI modules disconnected for bring-up.

Check the ESP firmware and its pin mapping separately. A new SuperMini
may have different firmware. Follow the [Espressif UART1 pin assignment](https://docs.espressif.com/projects/esp-at/en/latest/esp32c3/Get_Started/Hardware_connection.html)
with hardware flow control disabled. The [station commands](https://docs.espressif.com/projects/esp-at/en/latest/esp32c3/AT_Command_Set/Wi-Fi_AT_Commands.html)
use the ESP-AT response format. COM2 at 27 MHz uses 8N1 and divisor 15,
giving 112500 baud. The nominal 115200 peer differs by 2.34 percent.
If supported, configure the peer separately for 112500 to match.

Each command takes exclusive control of COM2, initializes the port and
clears the FIFOs. Do not share it with another protocol. Timeouts count
polling attempts and depend on CPU and memory speed.

## Interpreting results

| Message | Check |
| --- | --- |
| COM2 absent | Check the FPGA build option and the scratch register at 0x2ff. |
| COM2 internal loop OK | Local serial logic works. The external wiring is untested. |
| COM2 loop mismatch | Test the UART and bitstream before connecting the radio. |
| COM2 timeout | Check power, pins, jumpers, firmware readiness and baud rate. |
| COM2 line error | Check for overrun, framing or break conditions. |
| Invalid AT reply / AT reply too long | Retry on an idle module. The limit is 511 bytes including echo and framing. Unexpected events can invalidate a reply. |
| ESP-AT error | Check command support or station configuration. |
| COM2 AT OK | The module answered the probe. |

Station values 0 to 4 correspond to idle, associated without IPv4,
associated with IPv4, connecting and disconnected. The loop command
disables loopback on every return path after enabling it.

## Offline checks

Run these from the OS checkout with the matching hardware tree.
The Python commands need Unicorn 2.1.4. The RTL test uses the Windows
Verilator setup in the hardware checkout. Neither accesses a board.

```powershell
pwsh -NoProfile -File scripts/build_hd.ps1
python -B tests/wifi_i386.py
python -B tests/boot_i386.py
pwsh -NoProfile -File tests/wifi_rtl.ps1
```

The i386 test boots the flat kernel with a register model. It covers
absent hardware, split responses, malformed data, errors, timeout and
recovery. The RTL test runs that kernel on the compact CPU with real
16550 RTL, an ideal 115200 baud scripted peer, byte RAM and a port-level
COM1 model. It omits board routing, physical clock variation, SDRAM timing
and radio firmware. Physical validation is still pending.

## 中文速查

在桌面菜单按 3 进入命令行。先运行 `wifi loop`，无需连接扩展板。
若提示 `COM2 absent`，先确认 FPGA 位流启用了 `-Uart2`。
使用 XEB-01A R0.3 时，确认 ESP32-C3 已装适配的 ESP-AT 固件，关闭硬件流控。
两侧断电后水平装好两枚跳帽，分别供电，等 ESP 启动完成。

依次运行 `wifi probe`、`wifi status` 和 `wifi ip`。
收到 `COM2 AT OK` 只说明模块已回应。状态命令区分空闲、已关联但等待地址、
已有 IPv4、连接中和已断开。静态地址在断开时也可能存在。
当前只有诊断和只读查询，请勿输入密码。尚未实现入网、网络套接字或在线软件包下载。
本版通过软件和 RTL 模拟，仍需实物验证。
