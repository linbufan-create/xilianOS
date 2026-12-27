# Cyrene desktop

The desktop runs inside the XilianOS foreground shell. The board owns the
text cells and handles each action. The host reads keys and sends plain
commands over USB serial. Use a C2 video build and select the monitor's
HDMI input. Close other serial terminals before connecting.

```powershell
# Load from XL32 READY. This replaces the SDRAM session.
pwsh -NoProfile -File scripts/boot.ps1 -Port COM4 -Desktop TUI
# Connect to an already running desktop-capable kernel.
pwsh -NoProfile -File scripts/boot.ps1 -Port COM4 -Attach -Desktop TUI
```

Use the actual serial port on your computer. In a plain serial shell type
`tui` to open the text interface and use the line commands below.

| Key | Shell command | Action |
| --- | --- | --- |
| Up / Left / W / A | `ui prev` | Previous item or preview page |
| Down / Right / S / D | `ui next` | Next item or preview page |
| Enter or Space | `ui open` | Open the selection |
| Escape or Backspace | `ui back` | Parent folder or previous view |
| Home | `ui home` | Workspace |
| R | `ui refresh` | Re-read the current directory |
| E | `ui note TEXT` | Replace the volatile note with up to 55 printable ASCII characters |
| Q | `ui exit` | Return to the shell and restore text colors and cursor |

Files lists RAMFS, the FAT32 card and device nodes. The browser reads up to
64 entries per folder with a 271-byte path limit. It previews up to 1,024
bytes of a regular file. It replaces control and non-ASCII bytes with dots.
The browser only reads metadata for devices. It closes files before the next
key. It does not write to any volume. Open a new listing after changing media.

Notes shares one volatile string with `put` and `get`. System reports the
RAMFS allocation in 4 KiB blocks, expressed as KiB. The shell can still run
applications. Ordinary shell commands leave the desktop, while `ui status`,
`info`, `help`, `screen info`, `screen dump` and `fb dump` preserve it.
UART prompts and local command echoes never paint over the desktop.

The default UART and separate SPI kernel builds include the desktop. The
older single-bitstream `scripts/build_flash.ps1` uses `-ShellOnly` to fit the
compressed kernel and loader in the C2 pROM. Use `-ShellOnly` when testing
that kernel with `boot.ps1 -Attach -Test`. Its existing console and framebuffer
commands work independently of the desktop.

## Tests

```powershell
pwsh -NoProfile -File tests/ui.ps1
pwsh -NoProfile -File tests/ui_board.ps1 -Port COM4 -CheckSD
```

The host test uses simulated ports. The second command expects a running
kernel and exercises USB input. Omit `-CheckSD` when no FAT32 card is present.
Use the [capture tool](../scripts/capture.ps1) without `-Demo` to read actual
video RAM. RTL replay checks pixel generation up to the scanout. Verifying
the physical video link requires a monitor.
