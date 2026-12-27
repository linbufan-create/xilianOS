# Cyrene desktop

The desktop runs inside the XilianOS foreground shell. The board owns the
text cells and RGB332 pixels and handles each action. The host reads keys and sends plain
commands over USB serial. Use a C2 video build and select the monitor's
HDMI input. Close other serial terminals before connecting.

The menu appears at boot on a C2 board. It never delays the serial shell.
Type `1`, `2` or `3` and press Enter there to select TUI, GUI or shell.
On a serial-only board the shell starts directly. Use `ui` to reopen the
menu, or `tui` and `gui` to switch immediately.

![Mode selection](display/cyrene-menu.png)

| Text cells | RGB332 pixels |
| --- | --- |
| ![Cyrene TUI](display/cyrene-tui.png) | ![Cyrene GUI](display/cyrene-gui.png) |

These are FPGA RAM snapshots replayed with the Xilian-32 scanout RTL. The
[GUI](../kernel/ui/gui.c) draws its type, icons, flower and butterfly in
software. It repaints only affected rows for selection changes within one
list page. [TUI](../kernel/ui/tui.c) and GUI share the same
[selection model](../kernel/ui/model.c). There is one foreground view and
no local USB keyboard or pointer driver.

```powershell
# Load from XL32 READY. This replaces the SDRAM session.
pwsh -NoProfile -File scripts/boot.ps1 -Port COM4 -Desktop Menu
# Connect to an already running desktop-capable kernel.
pwsh -NoProfile -File scripts/boot.ps1 -Port COM4 -Attach -Desktop Menu
```

Use `-Desktop TUI` or `-Desktop GUI` to skip the selector. Replace COM4 with
the actual serial port. In a desktop session press 1, 2 or 3 directly.
Choosing Shell or pressing Q keeps the connection open at the shell prompt.
Type `ui`, `tui` or `gui` and press Enter to resume keyboard navigation.
Ctrl+C detaches. Plain `-Attach` without `-Desktop` stays in line mode
and accepts the shell commands below.

| Key | Shell command | Action |
| --- | --- | --- |
| M | `ui menu` | Choose an interface |
| T / G | `tui` / `gui` | Switch directly |
| Tab | `ui toggle` | Switch renderers in place |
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
pwsh -NoProfile -File tests/ui_board.ps1 -Port COM4 -CheckSD -CheckPixels
```

The host test uses simulated ports. The second command expects a running
kernel and exercises USB input. With `-CheckPixels` it reads two full frames and compares their SHA-256 digests after a round trip through the selection list. Omit `-CheckSD` when no FAT32 card is present.
Use the [capture tool](../scripts/capture.ps1) without `-Demo` to read actual
video RAM. RTL replay checks pixel generation up to the scanout. Verifying
the physical video link requires a monitor.
