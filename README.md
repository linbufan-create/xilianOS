# XilianOS 0.3-dev

**[English](README.en.md) | [中文](README.zh.md)**

---

## XilianOS 0.3-dev (English)

A 32-bit operating environment with serial and optional screen output for Xilian-32 on the Tang Nano 20K.
Inspired by Cyrene.

The [COM2 diagnostics](docs/wifi.md) can test internal loopback with `wifi loop`
before an expansion board is attached. With ESP-AT connected, use `wifi probe`,
`wifi status` and `wifi ip` to check the module, station state and IPv4 address.

You can also [boot the i386 PC kernel from a GNU GRUB CD](docs/grub_pc.md)
in QEMU. This target uses Multiboot v1, COM1 and a volatile RAMFS. It keeps
the Tang Nano 20K boot path separate.

The [kernel](kernel/main.c) runs in SDRAM on the FPGA. The [FAT32 backend](kernel/fs.c)
uses the onboard microSD slot. PowerShell handles terminal input and serial transport.
The shell loads trusted static ELF32 applications. RAMFS supports writes in SDRAM. SD file creation requires a separate, explicit operation. One task runs at a time. A parent can start a child and collect its exit status. Programs share physical memory without isolation.

Build an ordinary C program with the [xos-cc compiler driver](docs/compiler.md).
It targets the compact i386 CPU and links the Linux startup code and small C
runtime. To try the example on an idle full kernel, select your serial port.

```powershell
python -B scripts/xos_cc.py -o build/CC.ELF tests/cc/main.c tests/cc/stats.c
pwsh -NoProfile -File scripts/run_elf.ps1 -Port COM4 -File build/CC.ELF -Arguments XilianOS
```

The [offline package manager](docs/packages.md) installs standalone i386
programs into RAMFS. Try `xpm -Ss`, `xpm -S uname` and `uname -a`.
Installed commands last for the current kernel session.

The [pacman port](docs/pacman.md) runs Arch's pacman 3.5.4 frontend and
libalpm as a static Linux i386 ELF. Each trusted RAMFS package can contain
one to eight files under `bin/`, up to 96 KiB combined. On the full kernel,
use an idle serial port to stage the client and database in a fresh
session, unless you already restored a [development snapshot](docs/xenv.md).

```powershell
pwsh -NoProfile -File scripts/stage_pacman.ps1 -Port COM4
pwsh -NoProfile -File scripts/boot.ps1 -Port COM4 -Attach
```

Then enter `pacman -Q`, `pacman -Qq` or `pacman -Ql pacman` at the XilianOS
prompt. To [identify a file's owner](docs/pacman.md#query-semantics), run
`pacman -Qo /ram/bin/pacman`. Use `pacman -Qi motd-data` after installing
the welcome program to see why the package is needed. The System window
shows whether the pacman executable is present. The
[local package walkthrough](docs/pacman.md#local-transactions) installs
a Linux i386 program with `-U`, invokes its uname syscall and removes it
with `-R`. Use ustar packages, either raw or gzip-compressed.
To [search installed packages](docs/pacman.md#searching-installed-packages),
run `pacman -Qs uname`. This finds `machine` by its description even after
you remove the installation archive. Add `-q` for names only. Use `-Ss` to
search packages available in the offline repository instead. Use the
current client throughout the session. Older clients can reject records
that contain the new description field.

To [build a package with Git and makepkg](docs/pacman.md#build-vercmp-with-git-and-makepkg),
run `python -B scripts/makepkg_vercmp.py` on the PC. This uses the
[vercmp recipe](ports/makepkg/vercmp/PKGBUILD) to compile Arch's version
comparator into a static i386 executable. The board's pacman installs the
adapted archive. Git and makepkg run on the PC.

For trusted C programs, try `python -B scripts/xaur.py --auto rot13`
on the PC. The [automatic builder](docs/aur.md#automatic-c-packages)
reads a subset of Make, CMake, Autoconf and Automake declarations, resolves simple
static source dependencies and cross-compiles for compact i386 without
running upstream shell recipes. Use the [batch tester](docs/aur_batch.md)
to check multiple programs. The [native packager](docs/aur_guest.md)
can also create a pacman archive in XilianOS from metadata and a
linked ELF. See [build detection and time](docs/aur_config.md) and
[POSIX file and memory support](docs/aur_posix.md) for the supported subset.

Inside XilianOS, [`xaur -S rot13`](docs/aur_sync.md) retrieves checked
sources from RAMFS or a [private COM2 mirror](docs/aur_network.md), resolves
source dependencies and builds a static i386 executable with the
[TinyCC SDK](docs/aur_sdk.md). It packages the result, installs it through
pacman and checks the installed file. The [compiler](docs/aur_compact.md)
targets integer C. A trusted host prepares the SDK, reads AUR Git and
fetches upstream HTTPS sources. The network tests use an emulated ESP-AT
module. Physical Tang Nano 20K and ESP32-C3 validation is still pending.

On a full Tang kernel, [`xenv save 0001`](docs/xenv.md) creates
`XAUR0001.ENV` on a compatible writable FAT32 card. It preserves TinyCC,
xaur, pacman, the installed binaries, package records and cached sources.
On a fresh boot, `xenv load 0001` restores them into RAMFS. A kernel built
with `-RestoreEnv 0001` tries the same trusted slot before the prompt.
Saving is explicit. Choose a new number for each snapshot.

The [AUR source adapter](docs/aur.md) cross-builds eleven reviewed programs.
Run `python -B scripts/xaur.py -S csvquote-git ddate grepcidr hello hexd minised urlencode xdump --repo` on the PC.
It verifies the pinned recipes and sources, then uses local build scripts.
[Transfer the bundle](docs/aur.md#install-by-name) to populate the offline
repository in RAMFS. Install in two groups to fit the shell's eight-word limit.

```text
pacman -S --noconfirm csvquote ddate grepcidr hello
pacman -S --noconfirm hexd minised urlencode xdump
linux /ram/bin/hexd -p -w4 /ram/pm.conf
linux /ram/bin/minised s/options/XOS/ /ram/pm.conf
```

Append `--inbox qprint fex bgrep` to the PC command to build three more
packages. [Transfer and install each archive](docs/aur.md#one-extra-package)
separately with `pacman -U`. Use `linux /ram/bin/qprint -d /ram/qp`
to decode quoted-printable text. If `/ram/fields` contains `red:green:blue`,
`linux /ram/bin/fex -f /ram/fields :2` prints `green`. To find the bytes
`58 ?? 53` in `XOS-XOS`, run `linux /ram/bin/bgrep -b 58??53 /ram/bytes`
with that input in `/ram/bytes`. The offsets are zero and four.

Build `csvquote-git` on the PC and install it as `csvquote`. For example,
`linux /ram/bin/csvquote -q Q /ram/csv` protects delimiters inside
Q-quoted fields. Use `-u` on the resulting stream to restore them.
`hexd -p -w4` shows four bytes per row in plain text. The editor
sends the transformed text to stdout and leaves the source file
unchanged. Try `linux /ram/bin/ddate 29 2 2024`
to convert a Gregorian leap day to the Discordian calendar. The other
tools print a greeting, filter local files by IP address, encode or decode
URL data and display file bytes. `-Si BASE` on the PC only reads metadata. There is
no on-board AUR helper or general PKGBUILD runner.

Build the [xostext package](docs/pacman.md#build-cat-and-head) with
`python -B scripts/makepkg_xos.py xostext`. The same adapter checks both
i386 executables. After installation, use `linux /ram/bin/cat /ram/pm.conf`
or `linux /ram/bin/head -n 1 /ram/pm.conf` to run the installed files.

Before installation, [inspect the archive](docs/pacman.md#inspecting-an-archive)
with `pacman -Qpil /ram/local.pkg.tar`. This shows the package name,
version, requirements and destination paths without touching the database.
Use `pacman -Qk machine` to find missing files after installation. Run
[`pacman -Qkk`](docs/pacman.md#checking-installed-files) to check sizes,
permissions and contents against installation records. `-Qqkk` lists
changed paths. A fresh bootstrap includes the client and its config in
this check. The database is separate from XPM. There is no network sync, signature
verification or support for current Arch Linux binary packages.

To install four Linux programs in one transaction, build the
[xostools example](docs/pacman.md#installing-multiple-programs) with
`python -B scripts/pacman_demo.py --tools`. The client checks every path
before creating files. `pacman -R --noconfirm xostools` checks all four
installed files before removing any of them.

Build the [numeric chmod package](docs/pacman.md#changing-file-modes)
with `python -B scripts/pacman_demo.py --chmod`. After installing it,
run `linux /ram/bin/chmod 600 /ram/example` on your own RAMFS file.
`pacman -Qkk` detects permission changes to tracked files.

The [dependency example](docs/pacman.md#checking-local-dependencies) pairs a
Linux i386 `motd` program with its welcome text. Use `pacman -T motd-data>=1.9`
at the XilianOS prompt to check the installed version. Each package can
declare up to eight direct dependencies. With both archives in RAMFS,
[preview their installation](docs/pacman.md#previewing-local-archives)
using `pacman -Up /ram/local.pkg.tar.gz /ram/local.pkg.tar`. Pacman checks
dependencies and destination paths without locking or writing the database.
To [install both packages](docs/pacman.md#installing-several-local-archives),
use `pacman -U --noconfirm /ram/local.pkg.tar.gz /ram/local.pkg.tar`.
The client installs the data before the program and reads only the
archives you supplied. Each `-U` command can replace only one installed package.
Use `pacman -Rp motd-data motd` to [preview removal](docs/pacman.md#previewing-a-removal).
It verifies the installed files and lists `motd` before its data without
locking the database or deleting files.
To [remove both packages](docs/pacman.md#removing-several-packages) together,
run `pacman -R --noconfirm motd-data motd`. Pacman checks both packages,
then removes the program before its data. If another installed program
still needs the data, the entire request fails before either is removed.

For [automatic dependency cleanup](docs/pacman.md#removing-unneeded-dependencies),
preview `pacman -Rsp motd` and review the package names. Run
`pacman -Rs --noconfirm motd` to remove the program and dependencies
it alone needs. Shared dependencies, explicit installs and unrelated
orphans stay in place unless you name them explicitly.

For a fresh installation by name, place trusted packages in the
[offline repository](docs/pacman.md#offline-repository) at `/ram/repo`.
`pacman -Sl` lists its contents. Try `pacman -Ss message` to search names
and descriptions, then `pacman -Si motd` to check the dependencies and
installed size before installing. `pacman -S --noconfirm motd` installs
the missing `motd-data` dependency and the program in one transaction.
The i386 guest resolves versions, checks all paths and rolls back earlier
members if a later install fails. The repository holds up to eight archives,
one per package name.

To [preview an installation](docs/pacman.md#previewing-an-installation),
run `pacman -Sp motd machine`. It lists the local archives in installation
order, including missing dependencies. Add `--print-format=%n-%v` to see
names and versions instead. The preview leaves the database unlocked and
does not install anything.

To [install several programs together](docs/pacman.md#installing-several-targets),
use `pacman -S --noconfirm motd machine` with both programs and their
dependencies in the repository. The client holds one database lock,
reads each archive once and installs shared dependencies once. Add
`--needed` to skip equal versions. A named upgrade takes one target.

Run [`pacman -Qu`](docs/pacman.md#finding-offline-updates) to see the
installed and available versions of packages with newer local archives.
`pacman -Qm` lists installed names missing from the offline repository.
`pacman -Qt` lists packages with no installed dependents. It includes
explicitly installed programs, so review the list before removing anything.

Use [`pacman -Qdt`](docs/pacman.md#installation-reasons) to find packages
marked as dependencies that no installed program requires. `-Qd` lists all
packages marked as dependencies and `-Qe` lists explicit installs.
Records from older clients count as explicit.

On a named `-S` or local `-U`, [`--asdeps` or `--asexplicit`](docs/pacman.md#setting-the-installation-reason)
sets the reason for every package installed or upgraded in that transaction,
including new dependencies. Otherwise upgrades keep the original reason.
Packages skipped by `--needed` keep their reason in either case.

To [change one installed package's reason](docs/pacman.md#changing-an-installed-packages-reason)
without reinstalling it, run `pacman -D --asdeps --noconfirm machine` or
`pacman -D --asexplicit --noconfirm machine`. Changes require a kernel
with RAMFS `rename` and a package with tracked files.

To [upgrade installed packages together](docs/pacman.md#offline-system-upgrade),
put one archive per name in `/ram/repo`. Use `pacman -Sup` to check the
plan, then `pacman -Su --noconfirm` to apply it. For example, `motd`
and the exact `motd-data` version it requires can change in one transaction.
The client checks the resulting dependencies and preserves installation
reasons. It also installs [new dependencies](docs/pacman.md#new-dependencies-during-upgrades)
required by these updates, including dependencies of dependencies.
`-Sup` shows the full plan. `-Qu` only lists newer installed names.
No network refresh is involved.

To [upgrade by name](docs/pacman.md#upgrading-by-name), put the new versions
in the offline repository. Run `pacman -S --needed --noconfirm motd-data`
before `pacman -S --needed --noconfirm motd`. Each command replaces one
installed package, skips an equal version and rejects a downgrade.
Preview `pacman -Sp motd-data` to see any new dependencies that will
be installed with it. If an existing provider needs a different version,
upgrade it separately or use `-Su` to check the whole group.

To [upgrade from an archive](docs/pacman.md#upgrading-a-local-package),
use `pacman -U --noconfirm` with a newer archive of the same name. The
client checks the old files and both directions of the dependency graph
before replacing anything. If installation fails, it attempts to restore
the previous files and database records from memory.

The [Cyrene desktop](docs/desktop.md) lets you choose an 80x30 text interface,
a graphical desktop or the shell. The optional [1080p30 build](docs/desktop.md#wide-desktop)
fills the screen with a 320x180 indexed desktop. The Plasma-inspired layout
includes a launcher, fixed task buttons and a RAMFS indicator. Other C2 builds use the
160x120 RGB332 plane. The [three-slot boot image](docs/hd_boot.md) can load
the same HD kernel from SPI Flash or an additional SD file. For an XOS1
file larger than 128 KiB, the [HD build](scripts/build_hd.ps1) automatically
compresses the slot C copy with LZ4. The SD copy stays uncompressed. The
flat kernel is limited to 192 KiB, its BSS must end by 0x40000 and the
stored C copy must still fit 128 KiB. Use the new HD boot stage for compressed
images. Use the PC keyboard over USB serial. Tab switches views without losing the selected file or note.
While reading a file, switch to Notes with F2 or System with F3. Press
F1 to return to the same folder, row and preview page. A blue line under
Files marks a view you can resume from the panel. On the wide desktop,
press F4 or click the far-right panel button to show the desktop. Repeat
to restore the window at its previous position and reading page.
In the HD USB viewer you can also click the active task button to hide
its window or split pair. Click the button with the short mint line to
restore it.
Press F5 or click Cyrene to [switch between applications](docs/desktop.md#switching-tasks).
Use the arrows or mouse wheel to select a card, Enter to switch or Esc to cancel.
In the wide USB viewer, hold Ctrl and press Tab to cycle through cards.
Use Shift to reverse direction. Release Ctrl to select or press Esc to cancel.
On early HD kernels the picker appears only in the USB viewer, and
Files may reopen at the storage view.
In the wide USB viewer, **Ctrl+1**, **Ctrl+2** and **Ctrl+3** select
Files, Notes and System. On the fixed panel, press the active task's
shortcut again to show the desktop. Repeat it to restore that window.
You can also scroll over the Files, Notes or System task buttons
in the USB viewer. Scroll down to advance or up to go back. The wheel
skips Shell so it will not end the desktop session.
F6 or a double-click on the title bar maximizes or restores a window.
In the current wide USB viewer, right-click the active title bar or
press **Alt+F3** to open the [window menu](docs/desktop.md#window-menu).
Select a layout or show the desktop. Press Esc to dismiss the menu.
In the wide USB viewer, hold **Alt** and drag with the left mouse
button anywhere inside a floating window, or drag its title bar.
Move to the top to maximize or to either side to tile it. Check the
shaded target before releasing. Press Esc to cancel.
On the wide desktop, use [Ctrl+Shift and the arrow keys](docs/desktop.md#placing-windows-with-the-keyboard)
in the USB viewer. Left and Right tile, Up maximizes and Down restores one level.
Maximized Files shows eight rows with sizes and previews two pages side by side.
To [read and take notes side by side](docs/desktop.md#working-side-by-side),
press F7 in Files, then F2 and F8 in Notes. Click either half to focus it.
Only one app accepts input at a time. The other shows its last view.
In the HD USB viewer, **Alt+Left** and **Alt+Right** focus the corresponding
tiled window. Use **Ctrl+D** to show the desktop and again to restore it.
The [compact panel](docs/desktop.md#compact-hd-panel) uses 24 by 24 pixel
icons at 1080p. Each task still has a 60 by 54 pixel click target. In Files, **Alt+Up** goes back
from a preview or up a directory. **Ctrl+R** refreshes the folder.

In the HD USB viewer, press **Alt+F2** and start typing an application
name. Press **Enter** when Apps appears to filter the list. **Esc** drops
the draft. Use Left/Right, Home/End or a click to move the caret, and
Backspace or Delete to edit either side. The viewer keeps the caret while
waiting for Apps. Select all with **Ctrl+A** or hold **Shift** while moving
the caret or clicking. Once Apps opens, **Ctrl+C** copies the selection
to the host clipboard and **Ctrl+X** cuts it as one undoable edit.
**Ctrl+V** inserts text or replaces a selection. Invalid pastes or queries over 22 characters leave the draft
unchanged. **Ctrl+Z** undoes a draft edit and **Ctrl+Shift+Z** redoes it.
Use **Ctrl+Left/Right** to move by name segment. Hold **Shift** to extend
the selection. Drag inside the search field to select text. Double-click
and drag to select whole runs of letters and digits or separators.
**Ctrl+Backspace** and **Ctrl+Delete** remove part of a name at a time.
Review a program and press **F10** to run it.

Press F9 to open the [application launcher](docs/desktop.md#finding-and-launching-applications).
F11 filters built-in apps and executables in `/ram/bin`. Exact names
come first, then names starting with the search text, then other matches.
The launcher underlines the match in each result. In the HD list,
**Home** and **End** select the first and last result. **Page Up** and
**Page Down** move four results at a time without clearing the filter.
Press **Insert** to [pin or unpin](docs/desktop.md#launcher-favorites) the
selection. Up to eight favorites appear first when the search box is empty.
Press **Tab** in the HD app list to show only favorites. Press it again
to return to all apps with the same search. The USB viewer also accepts
a click on the gold **Pinned** counter. To reorder favorites, clear
the search in Favorites and use **Ctrl+Up** or **Ctrl+Down**, or click
**Up** or **Down** in the wide viewer. The selection follows the app
and the All view shows the same order until the session ends.

Press **Ctrl+R** in the list to see the [last eight apps opened from
the launcher](docs/desktop.md#recent-applications). Use the same shortcut
to go back. The history is local to the running session. In Recent, press
**Delete** and confirm with **Y** to clear the entire history, including
filtered entries. **Esc** cancels. Favorites and files stay in place.
In the wide USB viewer,
**Ctrl+Space** opens or closes the launcher. Type `motd` directly
in the list and press Enter to apply the filter. **Ctrl+F** opens the search
dialog. A blank search clears the filter. Press Enter again to select
`motd`, check its path, then press F10 to run it or Esc to cancel. On the
[confirmation card](docs/desktop.md#program-arguments), press F11 to edit
arguments for this launch. In the wide USB viewer, Ctrl+V opens the
argument editor with a valid clipboard line. Ctrl+Up recalls the last
acknowledged arguments for this program in the current viewer. Review the text before
confirming and press F10 to run. The HD desktop shows the output and exit
status. Press Enter to return to your workspace or F12 to review the last
output without starting the program again.

In the wide USB viewer, drag a title bar, click a file or scroll the preview.
For a board already running the desktop, run the following in an interactive
PowerShell terminal to see C2 video RAM or the wide desktop's drawing buffer on the computer.

```powershell
pwsh -NoProfile -File scripts/boot.ps1 -Port COM4 -Attach -Mirror
```

This [optional viewer](docs/desktop.md#usb-display-without-a-monitor) needs
Python with Tk and a matching hardware checkout. It reads one frame after
each action. For HDMI and keyboard input alone, replace `-Mirror` with
`-Desktop Menu`.

![Wide desktop from the kernel drawing buffer, replayed by the FPGA RTL](docs/display/cyrene-wide.png)

![Cyrene GUI replayed from Tang Nano 20K framebuffer RAM](docs/display/cyrene-gui.png)

## Connect to an already programmed board

In PowerShell 7, run the following from this checkout with the correct serial port.

```powershell
pwsh -NoProfile -File scripts/boot.ps1 -Port COM4 -Attach
```

The terminal uses 562500 baud, 8N1. At an idle prompt Ctrl+C detaches. Each prompt
has a record separator (0x1E) before `xos> ` so text in a file cannot end a response.
Commands take at most 63 printable ASCII characters including the command itself.

| Command | Action |
| --- | --- |
| help | List commands |
| info | Show version and compiled hardware target |
| screen info | Identify the [screen console and framebuffer](#screen-console-and-framebuffer) |
| sdboot | Boot the trusted SD kernel and discard the current RAM session |
| sd | Verify sector zero and show FAT32 partition, starting LBA and sector count |
| xenv save 0001 | Save a new [AUR development snapshot](docs/xenv.md) on the full Tang kernel |
| xenv load 0001 | Restore the named snapshot without overwriting an existing environment |
| save /ram/note NOTE.TXT | Create a new file on a compatible SD card using a write-enabled FPGA build |
| mounts | Show fixed mount paths and access modes |
| mkdir /ram/docs | Create a volatile directory |
| write /ram/note hello | Create or replace a RAM file |
| append /ram/note ! | Append text, creating the file if absent |
| cp /sd/HELLO.ELF /ram/hello | Copy into a new RAM file |
| rm /ram/note | Remove a RAM file |
| rmdir /ram/docs | Remove an empty RAM directory |
| xpm -Ss | Search the bundled catalog, optionally followed by a case-sensitive term |
| xpm -S wc | Install the word count program into /ram/bin |
| xpm -Q | List installed programs and versions |
| xpm -R wc | Remove the managed copy of wc |
| pwd | Show the working directory, initially /sd |
| cd /ram | Enter RAMFS. Bare cd goes to /ram and cd - swaps to the previous directory |
| ls | List the current directory |
| ls /DOCS | List a directory, showing file sizes in bytes and available short aliases |
| cat /DOCS/README.TXT | Print text from a file |
| run :demo World | Load and call the bundled ELF32 demo |
| run :libc | Run the bundled C main, heap and printf example |
| run :libc / | Enumerate up to 128 directory entries with readdir |
| run :libc /TEST.TXT | Show size and read position, seek back to verify the first byte and report the end offset |
| linux PATH [ARGS] | Start a trusted static ELF32 with the Linux i386 entry stack |
| linux :memory /ram | Check anonymous pages, vector I/O and process information |
| linux :files /ram | Exercise Linux descriptors and directory records on RAMFS |
| linux :files /sd/XOSTEST.TXT readonly | Check an existing SD file without printing its contents |
| linux :abi alpha "two words" | Check the stack, registers, errno and exit status |
| run :idt | Check programmable gates, nesting and system calls on an IDT-capable FPGA |
| run :int80 | Check INT 80h register preservation, errors, heap and exit (expected status 42) |
| run :sys | Check the heap, output and error returns, then deliberately exit with 42 |
| run :sys - | Read one line from stdin and echo it |
| run :sys /TEST.TXT | Check independent file offsets, close and descriptor reuse without printing file data |
| run /HELLO.ELF World | Load an executable from FAT32 and return to the shell |
| put TEXT | Replace the volatile RAM note (up to 59 characters) |
| get | Display the note |
| halt | Return to the ROM loader and close the terminal |

Each SD command remounts the first usable FAT32 primary partition
(MBR type 0x0B or 0x0C), or a FAT32 volume directly at LBA 0. Use an SDHC/SDXC
card with 512-byte sectors. GPT, extended partitions, exFAT and NTFS are unsupported.
Paths start at root. Spaces in a path are literal, with no surrounding quotes.
Use a short alias if a long name does not fit. Non-ASCII characters display as
question marks. Output normalizes newlines and replaces control bytes except tabs.
The console shows at most 128 entries or 8192 bytes of file data per command.
For listing and text display a 256-sector read budget bounds work on damaged media. A budget overrun reports a read error.

## Screen console and framebuffer

Use an Xilian-32 [video build with the C2 ports](https://github.com/linbufan-create/xilian32/blob/feat/video-console/docs/video.md).
Keep USB connected for input. The optional HDMI output carries DVI-compatible
720x480 video with a centered 640x480 canvas. A serial-only build still runs
the shell. Older video builds mirror COM1 and refresh the whole framebuffer
on each write. Run `screen info` to see which driver is active.

| Command | Effect |
| --- | --- |
| `screen demo` | Show all 16 colors and their numbers |
| `clear` | Select text, erase in the current colors and home the cursor |
| `cursor 4 12` | Move the next prompt to column 4, row 12. Coordinates start at zero and end at 79, 29 |
| `color 14 0` | Set foreground and background for subsequent characters. Default is `color 7 0` |
| `fb demo` | Draw RGB332 bars and a checkerboard. Use `fb text` to see the terminal again |
| `run :fb` then `fb show` | Draw the [native C example](apps/fbdemo.c) and show its retained image |
| `linux :fb` | Exercise [i386 fbdev calls](tests/linux_fb.c) on an INT 80h and C2 build |
| `screen test`, `fb test` | Replace screen contents and check text or pixel RAM through FPGA readback |

The [terminal](kernel/console.c) drives 80x30 printable ASCII cells independently
of the UART. Shell input echoes on the screen only. Standard output and error
also go to USB. Open `/dev/console` with O_WRONLY for screen-only writes.
It accepts CR, LF, BS, TAB, FF, CSI H/f (one-based row and column), A/B/C/D,
2J, K, ?25h/l and basic 16-color SGR. For example, a C string
`"\033[2J\033[3;5H\033[96mHello\033[0m"` clears and writes bright cyan text.
There is no local keyboard. On exit the shell restores its previous colors,
shows the cursor and switches back to text.

Both targets offer [character devices](kernel/devfs.c) under `/dev`.
Reads from `null` return EOF. Reads from `zero` and `full` return zeros.
Writes to `null` and `zero` discard the data. Writes to `full` return ENOSPC.
The display devices reject create, truncate and append flags.
`/dev/fb0` is a seekable character device. The image has 120 lines of 160
bytes each, for 19,200 bytes total. Pixel (x,y) is at `160*y+x` from the top left. Bits 7:5 are red, 4:2 green, 1:0 blue.
A write selects graphics. A read uses the kernel shadow shared across opens.
The first update initializes the full frame. C2 writes then update only the
affected range. Reads and writes stop at the end. At offset 19200 a read
returns zero and a nonempty write fails with ENOSPC. Seeking beyond is invalid.
Updates may tear. Applications must use the driver to keep the shadow in sync.

The [i386 layouts](apps/fb.h) support the two read-only
[Linux fbdev](https://docs.kernel.org/fb/api.html) queries through ioctl 54.
There is no file-backed mmap, mode setting, panning or user-accessible
physical framebuffer address. Unsupported requests return ENOTTY.
On hardware with no video, device opens return ENODEV.

```powershell
pwsh -NoProfile -File tests/display.ps1
# With the new kernel already running on a C2 board
pwsh -NoProfile -File tests/display_board.ps1 -Port COM4
```

The host test uses simulated I/O. The board test leaves the kernel running
and changes the displayed contents. Use `-Legacy` for the older video build.
The C2 framebuffer test compares all 19,200 bytes against an address-dependent
pattern in FPGA RAM, then checks the last-byte boundary. Use a monitor to
check the connector, sync and colors.

### Viewing the board without a monitor

These commands replace the displayed content with known examples and capture
the actual character and pixel memories. Close other COM4 terminals first.

```powershell
pwsh -NoProfile -File scripts/capture.ps1 -Port COM4 -Plane Text -Demo -Render
pwsh -NoProfile -File scripts/capture.ps1 -Port COM4 -Plane Pixels -Demo -Render
```

The [capture tool](scripts/capture.ps1) runs `screen dump` or `fb dump`
on the serial shell. It verifies the dimensions and checksum, then saves
a new raw file under `build/`. Text is 2,400 (character, attribute) pairs.
Pixels are packed RGB332. Without `-Demo` the existing plane is read, including
any prompt and command echo on the text screen. Initialize pixels before
reading them. Without `-Render` no simulator or image converter is needed.

With `-Render`, [Xilian-32](https://github.com/linbufan-create/xilian32/tree/feat/video-console)
replays the bytes through the RTL video ports in Verilator. FFmpeg converts
the resulting 720x480 PPM to a PNG. Set `-Hardware` to the hardware checkout
if it is outside the default location. The cursor is hidden for the replay.
The images below show reconstructed FPGA memory, not HDMI captures.

![Text RAM replay](docs/display/text.png)
![RGB332 RAM replay](docs/display/pixels.png)

## VFS and RAMFS

The [VFS](kernel/vfs.c) owns four shared descriptors (3 through 6), access modes,
file positions and dispatch to [three backends](kernel/vfs.h). Shell commands,
the ELF loader and program syscalls use the same interface. Use `mounts` to
show the fixed routes. The `sd` command probes whether the card is present.

| Path | Storage | Lifetime |
| --- | --- | --- |
| /dev | [Device files](kernel/devfs.c), based on hardware capabilities | Current kernel session |
| /ram | [RAMFS](kernel/ramfs.c), read/write without a card | Until the kernel restarts |
| /sd | [FAT32](kernel/fs.c), read-only | Physical microSD |
| / | Legacy alias for the FAT32 root | Physical microSD |

Absolute mount names match whole components, case sensitively.
Root enumeration retains SD contents. Use `ls /ram` to see volatile files.
Use `/sd/ram` or `/sd/dev` for SD directories with those names. The
[shell](kernel/fs_shell.c) resolves relative paths from `pwd`, including
both sides of `cp`, the source of `save` and the executable for `run` or
`linux`. The initial directory is `/sd`. The [path walker](kernel/path.c)
checks directories before traversing `..`. Native guest file calls retain
their original raw paths and bare names on SD. Linux guests inherit a private
copy of the shell directory. A live RAM working directory is busy until
both the shell and the Linux guest have left it.
RAMFS accepts nested directories and case-sensitive printable ASCII names up to
63 bytes per component, excluding slash, backslash, dot and dot-dot components.
The command line still has a 63-byte total limit. For write, append and cp, the
first path ends at the first space. Text is stored without an added newline.

```text
cd /ram
linux :cwd /ram
pwd
mkdir work
write work/note Xilian
append /ram/work/note OS
cat /ram/work/note
run :libc /ram/work/note
rm /ram/work/note
rmdir /ram/work
```

With a trusted HELLO.ELF on the card, try `cp /sd/HELLO.ELF /ram/demo` and
`run /ram/demo World`. Copy requires a new destination and removes an incomplete
copy on error. Applications can also create files in /ram, exit, and leave them
for the shell or the next program. Closing an open file releases its descriptor.
Removing an open object returns EBUSY. Nonempty directories return ENOTEMPTY.

The full kernel indexes each file in groups of 16 blocks. A shared table
provides space for every full group plus one partial group per file.
The C2 recovery build uses a direct map to keep the compressed code small.
The 640 KiB data pool uses 160 blocks of 4096 bytes at [0x60000, 0x100000),
between ELF staging and the app arena. Kernel BSS holds metadata for 63 files
and directories plus the mount root. Empty files consume no blocks. A write
past EOF zero-fills the gap. Each write checks total space before allocating,
so ENOSPC preserves the file and cursor for that call. An earlier successful
truncate or write is independent. There are no ownership checks or permissions
beyond mount policy and descriptor mode. Only run trusted applications.

## ELF32 applications

[Check the Linux ELF layout](docs/uart_elf.md#offline-layout-check) before
uploading. For example, `python -B scripts/check_elf.py build/makepkg_vercmp.elf`
uses the kernel loader on the PC. It checks the memory layout and initial
stack without running the file. Instructions and system calls still need
runtime testing.

With a full kernel running, [send a trusted Linux i386 ELF over USB](docs/uart_elf.md)
without installing it or restarting XilianOS. Close the interactive connection first.

```powershell
pwsh -NoProfile -File scripts/build_app.ps1 -LinuxAbi
pwsh -NoProfile -File scripts/run_elf.ps1 -Port COM4 -File build/ABI.ELF -Arguments 'alpha "two words"'
```

This probe returns 37. Only a subset of the Linux i386 ABI and instruction set
is available. Use non-interactive, static programs linked for this memory layout.

Only run trusted code. Applications share SDRAM and hardware access with the kernel.
Applications can use the original call gate or INT 80h with a matching FPGA and kernel.
Most Linux binaries still need a port. XilianOS has its own entry convention and file records. There is no process isolation or timeout.
A fault or HLT returns to the ROM, and a hung app may require a board reset.

If the board boots v0.2 from flash, attach and issue `halt` first. Then use the
commands below to build and temporarily upload this development kernel at XL32 READY.

```powershell
pwsh -NoProfile -File scripts/boot.ps1 -Port COM4
```

Try `run :demo World` without a card. The kernel passes the complete embedded
ELF file through the same validator and segment loader as a file from FAT32.
To use the SD path, place build/HELLO.ELF in the FAT32 root using a card reader
while the board is off. After booting the development kernel use
`run /HELLO.ELF "two words"`. Output includes `Hello from ELF32 two words`
and `Exit 0`. The parser accepts eight words including the path and double quotes
around a complete word. The console line limit still applies.

Use [hello.c](apps/hello.c) as a starting point. Build a separate app from the repo root:

```powershell
pwsh -NoProfile -File scripts/build_app.ps1 -Source apps/hello.c -Output build/MYAPP.ELF
readelf -h -l build/MYAPP.ELF
```

- [ABI v1](apps/xos.h) calls the ELF entry as i386 cdecl with argc, a null-terminated
  argv vector and the console API. Return a signed int to resume the shell.
  The [linker script](apps/app.ld) uses xos_main as entry. Use the compact core's
  instruction subset. ELF machine type alone does not guarantee CPU compatibility.
- [The loader](kernel/elf32.c) accepts little-endian i386 ET_EXEC up to 3 MiB
  and 16 program headers. It validates ordered, nonoverlapping PT_LOAD ranges
  and a file-backed executable entry before copying any segment. It clears BSS
  on each launch. Linux entry accepts [static PIE](docs/uart_elf.md#static-pie).
  The full and PC kernels also allow guest startup code to apply checked
  `R_386_RELATIVE` fixups. [Static TLS](docs/grub_pc.md#static-musl)
  works with Linux ET_EXEC on PC and on the [optional compact GS
  profile](docs/uart_elf.md#compact-static-tls). Neither target loads an interpreter.
- The kernel ends before 0x40000. Files up to 128 KiB stage at 0x40000..0x5ffff.
  Larger files temporarily occupy the high end of the application region.
  All loaded segments and BSS must fit below the staged file. The application
  region is [0x100000, 0x780000). The native `run` stack grows down from 0x7eff00.
  The next 256 bytes hold argv and argument strings.
  The kernel retains the top 64 KiB. These are conventions, not hardware guards.
  FAT reads after open allow two sector reads per 512 bytes of ELF, rounded up.
- The implementation uses [xv6 format definitions](third_party/xv6/README.md).
  References include the [ELF program header specification](https://gabi.xinuos.com/elf/07-pheader.html)
  and [Linux binfmt_elf](https://github.com/torvalds/linux/blob/master/fs/binfmt_elf.c).

## Writing C applications with the bundled libc

The [small static library](libc/) supplies a startup shim for ordinary C programs.
Build [libdemo.c](apps/libdemo.c) or substitute your own source file.

```powershell
pwsh -NoProfile -File scripts/build_app.ps1 -Libc -Source apps/libdemo.c -Output build/LIBC.ELF
```

The script builds libc.a with Clang and ar in an isolated build directory. LLD links
the required functions into a standalone ELF32 file. No shared library is needed
on the card. The bundled `run :libc` uses this same example without a card reader.
Without `-Libc`, applications still supply their own xos_main.

For example, this application reads one line from a FAT32 file passed as argv[1].
Save it as first.c, build with `-Libc -Source first.c -Output build/FIRST.ELF`,
copy the executable to the card and use `run /FIRST.ELF /TEST.TXT`.

```c
#include <stdio.h>
#include <errno.h>

int main(int argc, char **argv) {
  if (argc != 2) return 1;
  FILE *f = fopen(argv[1], "rb");
  if (!f) return errno;
  char line[96];
  if (fgets(line, sizeof line, f)) printf("%s", line);
  int error = ferror(f) ? errno : 0;
  if (fclose(f) && !error) error = errno;
  return error;
}
```

The [headers](libc/include/) define the supported subset.

- Streams are unbuffered. fopen accepts r, w, a and their update (+) and binary
  (b) variants. Only /ram accepts writable modes. Use fread, fgets, fgetc, ftell,
  fseek, rewind, feof, ferror, clearerr and fclose. File input preserves CR and LF.
  fwrite, fputs and fprintf can target the console or a writable RAM file.
  For append mode every write goes to the current end even after seeking.
- printf, fprintf and snprintf support %d, %i, %u, %x, %X, %s, %c and %%,
  decimal field widths up to 4096 and numeric zero padding. There is no precision,
  length modifier or floating-point formatting.
- open, read, write, close and lseek operate on descriptors. stat supplies size
  and synthesized mode bits. Use mkdir, unlink and rmdir in /ram. For directories use opendir, readdir and
  closedir. Copy names before the next readdir on that stream. Set errno to zero
  before reading to distinguish end of directory from an error on a null return.
- The allocator uses 16-byte alignment, splits and coalesces free blocks and
  releases the free tail with brk. Use malloc, calloc, realloc and free without
  changing the break separately. Basic string and memory functions, exit and
  single-task errno are included. Descriptor calls convert negative errors to
  -1 and set errno. This is a freestanding subset for the XilianOS ABI.

## System calls on the compact core

### Linux i386 static entry

Use `run` for native cdecl applications. `linux PATH [ARGS]` jumps directly
to the ELF entry with a 16-byte aligned ESP, zero EDX and EBP, and no return
address. Use trusted code on a bitstream with INT 80h. Exit with syscall 1
or 252 (exit_group). Both return the low 8 bits of the status to the shell.

```text
linux :abi
linux :abi alpha "two words"
linux /sd/ABI.ELF alpha "two words"
```

The first two commands run the [built-in standalone ELF](tests/linux_entry.s).
Expect `i386 stack envp auxv regs errno OK` and `Exit 37`. A negative control,
`linux :abi wrong`, returns 11. The SD example requires an existing file.
Build `build/ABI.ELF` with `pwsh -NoProfile -File scripts/build_app.ps1 -LinuxAbi`.
Use `-Source` and `-Output` for a freestanding source with its own `_start`.

The [initial stack](kernel/linux_stack.c) uses the top 4 KiB application page.
ESP points to argc, followed by argv pointers and NULL, envp pointers and
NULL, then auxv pairs ending in AT_NULL. Shell launches accept up to eight
words including argv[0]. The board shell sets `PATH=/ram:/sd`, `HOME=/` and `LANG=C`. Auxiliary
values include the mapped program headers, page size, entry, platform,
executable path and synthetic user IDs. AT_RANDOM is omitted without an
entropy source.

[execve](docs/execve.md) replaces the active Linux program with a RAMFS
executable. The caller supplies up to 16 arguments and 16 environment strings,
all within one initial stack page. The PID, working directory, umask and
shared file positions survive.

The full kernel supports [fork and wait](docs/fork.md) for one child at a
time. The child runs first. Either task can yield or block on a pipe.
The parent can poll with WNOHANG or wait for exit, as in the
[spawn example](apps/tools/spawn.c). There is no timer preemption. If
the parent exits first, its foreground job ends with it.

The [pipeline runner](docs/pipes.md) uses `pipe2`, `fork`, `dup2` and
`execve`. By default it checks producer success before starting a consumer
and holds at most 4096 bytes. In `/ram/bin` the arguments
`-s cat /ram/rows | minised -n 600p` stream a longer file through the
same 4 KiB pipe and return the consumer's status. Switching requires the
two images, heaps and private mappings to fit in 1144 KiB combined.
A stalled request without a runnable peer returns -EAGAIN.

For [experimental dynamic linking](docs/dynamic.md), install `xosdyn` and
run `linux /ram/bin/ld-xos /ram/bin/dyn 7`. The explicit interpreter loads
one sibling shared library. This example prints `dynamic 42`. The kernel
still rejects direct launches of programs requiring `PT_INTERP`.

For direct loading use a little-endian i386 static ET_EXEC or a supported static PIE.
After applying any fixed load bias, PT_LOAD segments must fit
`[0x100000, 0x780000)` and one must include the entire file-backed program
header table. While both tasks are live, a replacement image must end
at or below `0x400000`. Applications share the same physical address space. The default compact build rejects PT_TLS. The GS-enabled build
offers one thread pointer. Linux mode uses six INT 80h argument registers and
raw negative errno returns, with raw brk semantics. Unsupported calls
return -ENOSYS. Native file records and
signed exit values remain available through `run`.

### Linux i386 memory, vector I/O and process information

Run `linux :memory /ram` to start the [standalone ELF](tests/linux_memory.c).
It opens `/ram/stage3` exclusively and unlinks it while open. An existing
file with that name is left untouched and the test stops. Expect
`i386 memory OK` followed by `Exit 0`. For the serial input check, use
`linux :memory /ram input` and enter `abc` at the stdin prompt.

| i386 number | Call | XilianOS behavior |
|---|---|---|
| 2 | fork | One parent and one child, child first. Requires a free 2 MiB snapshot window |
| 7, 114 | waitpid, wait4 | Reap a normal exit. Use a null rusage pointer for wait4 |
| 11 | execve | Replace the active image on full kernels. The C2 recovery shell returns -ENOSYS |
| 42, 331 | pipe, pipe2 | One 4096-byte FIFO on full kernels. Supports O_CLOEXEC and O_NONBLOCK |
| 82, 142 | select, _newselect | Full kernels support one 32-bit word per descriptor set |
| 158 | sched_yield | Full kernels can switch to a runnable peer |
| 168, 308, 309, 413, 414 | poll, pselect6, ppoll and time64 forms | Full kernels support [readiness checks and cooperative waits](docs/poll.md). No timed sleep or signal mask |
| 90, 192 | mmap, mmap2 | Full kernels support [private snapshots of regular files](docs/filemap.md). Pass a byte offset in the old argument block or a page offset to mmap2 |
| 192 | mmap2 | All profiles support private anonymous read/write pages with prot 3, flags 0x22, fd -1 and offset 0 |
| 163 | mremap | Full kernels can [resize an anonymous mapping](docs/filemap.md#resize-an-anonymous-mapping). Set MREMAP_MAYMOVE to allow relocation |
| 91 | munmap | Page-aligned start and a nonzero length rounded up to 4 KiB. A partial unmap preserves both neighbors |
| 180, 181 | pread64, pwrite64 | Use an explicit 64-bit byte offset without moving the shared file position |
| 145, 146 | readv, writev | Up to 1024 i386 pointer/length pairs. Skip empty buffers, stop on short transfers and return bytes already transferred on a later error |
| 20, 64, 224 | getpid, getppid, gettid | The initial PID is 1 with parent 0. Child PIDs start at 2. Each TID matches its PID |
| 258 | set_tid_address | Current TID, no shared address space or exit wakeup |
| 243, 244 | set_thread_area, get_thread_area | Three i386 GDT slots on PC, one slot on GS-enabled compact hardware |
| 65, 132, 147 | getpgrp, getpgid, getsid | Group and session 1. PID arguments accept 0, 1 or the current child PID until reaped |
| 24, 47, 49, 50, 199-202 | getuid, getgid, geteuid, getegid and 32-bit variants | All return 1000, matching auxv and file records |
| 122 | uname | Six 65-byte fields identifying XilianOS and i386 |
| 76, 191, 340 | getrlimit, ugetrlimit, prlimit64 | Read-only stack (448 KiB), descriptor (32) and address space (0x6f0000 bytes) limits for this task |

The [allocator](kernel/linux_memory.c) uses free physical SDRAM between
the heap and 0x780000. It tries a page-aligned hint, then searches downward.
Every allocation is zeroed before use. A conflicting `brk` returns the old
break. Running out of contiguous pages returns -ENOMEM. Private file
mappings copy RAMFS or FAT32 data immediately. Changes stay in memory.
For exact placement, `MAP_FIXED_NOREPLACE` returns `-EEXIST` on collision.
Shared mappings, MAP_FIXED and protection changes are unsupported. Each Linux launch
starts with an empty map. The kernel checks syscall buffers against live
pages, but direct CPU accesses after munmap cannot be trapped on this core.

The [dispatcher](kernel/syscall.c) snapshots the iovec table before reading,
so a destination can overlap a later descriptor. Total lengths above INT32_MAX
return -EINVAL. A console read stops after one line. File I/O shares offsets
with scalar reads and writes, including through dup. SD files remain read-only.

Run `pwsh -NoProfile -File tests/maps.ps1` with GCC for exhaustion, holes,
heap collisions and reuse. The `-LinuxProbe` board test below runs the same
MEMORY.ELF on WSL Ubuntu and the FPGA. The board also checks its fixed limits,
page reuse across launches and serial input. This freestanding test does
not require a Linux libc.

### Linux i386 filesystem interface

`linux` selects the [file ABI adapter](kernel/linux_fs.c). Native `run` keeps
its own records and descriptors. Numbers follow the [Linux i386 syscall table](https://github.com/torvalds/linux/blob/master/arch/x86/entry/syscalls/syscall_32.tbl).

| Numbers | Interface | Behavior |
| --- | --- | --- |
| 3, 4, 5, 6 | read, write, open, close | Restore standard streams on launch and allocate the lowest free descriptor |
| 19, 140 | lseek, _llseek | SET, CUR and END for regular files. _llseek writes an eight-byte result. Positions remain limited to 0 through INT32_MAX |
| 38 | rename | Move or atomically replace regular files within /ram. The source keeps its inode. Directory moves are unsupported |
| 15, 94, 306 | chmod, fchmod, fchmodat | Change permission bits on RAMFS files and directories by path or descriptor |
| 39, 60 | mkdir, umask | Create a RAMFS directory or exchange the current launch's creation mask |
| 295, 296 | openat, mkdirat | Open or create relative to a directory descriptor. New RAMFS objects honor the mask |
| 300 | fstatat64 | 96-byte status records, AT_SYMLINK_NOFOLLOW and AT_EMPTY_PATH with an empty string |
| 301, 302 | unlinkat, renameat | Use AT_REMOVEDIR for directory removal. Rename resolves source and destination independently within /ram |
| 106, 107, 108 | stat, lstat, fstat | 64-byte i386 records. With no symbolic links, lstat matches stat |
| 195, 196, 197 | stat64, lstat64, fstat64 | 96-byte i386 records with wide size and inode fields |
| 33, 307, 439 | access, faccessat, faccessat2 | Existence and owner permission checks for paths and open objects |
| 12, 133, 183 | chdir, fchdir, getcwd | Private directory per Linux launch. The returned byte count includes the final NUL |
| 141, 220 | getdents, getdents64 | Variable records aligned to four or eight bytes, with dot entries, type and next cookie |
| 41, 63, 330 | dup, dup2, dup3 | Duplicates share offset and append state. Separate opens have independent offsets |
| 54 | ioctl | FBIOGET_VSCREENINFO and FBIOGET_FSCREENINFO on /dev/fb0 |
| 55, 221 | fcntl, fcntl64 | F_DUPFD, F_DUPFD_CLOEXEC, F_GETFD, F_SETFD, F_GETFL and append control via F_SETFL |

Each launch has 32 descriptor numbers backed by at most four independent VFS
opens. A successful execve closes only descriptors marked CLOEXEC.
Unlinking or replacing a
RAMFS file keeps its old contents accessible through existing handles
until the last close. Cross-mount renames return `-EXDEV`.
The Linux SD mount stays read-only.

A short directory buffer retains the next record and returns -EINVAL if
nothing fits. Seek directories to zero or an earlier returned cookie.
Cookies may change when the directory changes. Device and user IDs are
synthetic, timestamps are zero and FAT inode numbers are path hashes.
Aliases may differ and collisions are possible. Modes are descriptive,
without multi-user permission enforcement.

[Positioned I/O](tests/linux_positioned.c) takes the low and high words
of the offset in ESI and EDI. A read beyond EOF returns zero even if
the high word is set. Negative offsets fail with `EINVAL`. On RAMFS,
`O_APPEND` sends `pwrite64` to the end of the file, as on Linux.
Neither call changes the offset seen through `dup`. The SD mount stays
read-only and the console does not support positioned I/O.

Each Linux program starts with a file creation mask of `0022`.
[`umask`](https://github.com/torvalds/linux/blob/v6.12/kernel/sys.c#L1803-L1807)
returns the old mask and keeps the low nine bits of the new one.
For example, the [i386 probe](tests/linux_umask.c) checks that a request
for `0666` initially creates a `0644` file. With `0027`, a request for
`0777` creates a `0750` directory. Reopening an existing object leaves
its permissions unchanged. These bits are metadata for the single-user VFS.

[Mode changes](tests/linux_chmod.c) set the low nine permission bits
independently of `umask`. `fchmod` follows the open object even after
unlink and recreation of its name. Raw `fchmodat` takes three arguments.
The SD volume stays read-only. The RAMFS mount root, devices, standard
streams and files marked as installed by XPM reject changes. Setting an
execute bit does not register a file with XPM.

[Access checks](https://github.com/torvalds/linux/blob/v6.12/fs/open.c#L439-L520)
use the same owner bits as `stat`. Raw `faccessat` takes three arguments.
`faccessat2` accepts `AT_EACCESS` and `AT_SYMLINK_NOFOLLOW` in a single-user
VFS without symbolic links. With `AT_EMPTY_PATH` and an empty string it
can [check an unlinked open file](tests/linux_access.c). A write check on
the read-only SD volume returns `EROFS`. These calls are advisory.

[`fchdir`](https://github.com/torvalds/linux/blob/v6.12/fs/open.c#L547-L566)
changes the program's working directory using an open directory or its
duplicate. Closing or reusing the descriptor leaves the working directory
intact. A closed descriptor or `AT_FDCWD` returns `EBADF`. A regular file
returns `ENOTDIR`. The [i386 probe](tests/linux_chdir.c) also checks that
subsequent relative operations use the new directory.

The [directory-relative calls](https://github.com/torvalds/linux/blob/v6.12/arch/x86/entry/syscalls/syscall_32.tbl#L309-L316)
accept absolute paths regardless of the directory descriptor. For a
relative path, use [AT_FDCWD](https://github.com/torvalds/linux/blob/v6.12/include/uapi/linux/fcntl.h#L84-L135)
for the guest working directory or an open directory, including a duplicate
handle. The [dirfd probe](tests/linux_at.c) tests replacement across two
directories, invalid descriptors and unlinked files. The [emulated
UART test](tests/linux_at.py) runs the same ELF twice and checks that
the shell directory and an unrelated file survive.

```powershell
pwsh -NoProfile -File scripts/build_app.ps1 -LinuxAbi -Source tests/linux_at.c -Output build/DIRFD.ELF
python -B tests/linux_at.py build/XilianOS.bin build/DIRFD.ELF
pwsh -NoProfile -File scripts/build_app.ps1 -LinuxAbi -Source tests/linux_chdir.c -Output build/FCHDIR.ELF
python -B tests/linux_chdir.py build/XilianOS.bin build/FCHDIR.ELF
pwsh -NoProfile -File scripts/build_app.ps1 -LinuxAbi -Source tests/linux_access.c -Output build/ACCESS.ELF
python -B tests/linux_access.py build/XilianOS.bin build/ACCESS.ELF
pwsh -NoProfile -File scripts/build_app.ps1 -LinuxAbi -Source tests/linux_umask.c -Output build/UMASK.ELF
python -B tests/linux_umask.py build/XilianOS.bin build/UMASK.ELF
pwsh -NoProfile -File scripts/build_app.ps1 -LinuxAbi -Source tests/linux_chmod.c -Output build/CHMOD.ELF
python -B tests/linux_chmod.py build/XilianOS.bin build/CHMOD.ELF
pwsh -NoProfile -File scripts/build_app.ps1 -LinuxAbi -Source tests/linux_positioned.c -Output build/POSITION.ELF
python -B tests/linux_positioned.py build/XilianOS.bin build/POSITION.ELF
```

For a live comparison on an idle board with the corresponding kernel
and `ABI.ELF`, run the following from the repository root. It checks the
same six freshly built probes on WSL Ubuntu and in private RAMFS directories.
For an older kernel, `-LegacyDirFd` requires `ENOSYS` on all five directory-relative
calls. `-LegacyFchdir`, `-LegacyAccess` and `-LegacyUmask` require `ENOSYS`
on `fchdir`, all three access calls and `umask` respectively. `-LegacyChmod`
checks for `ENOSYS` on all three mode changes. `-LegacyPositioned` requires
both `pread64` and `pwrite64` to return `ENOSYS`. Each switch applies
only to its matching probe. These controls verify the older kernel's refusal.

```powershell
pwsh -NoProfile -File tests/linux_live.ps1 -Port COM4 -KernelPath build/XilianOS.bin -Uart -DirFd -Fchdir -Access -Umask -Chmod -Positioned
```

The [rename probe](tests/linux_rename.c) uses raw i386 system calls to
check inode identity, bad pointers and reads through a duplicate handle
after replacement. With a current kernel image and Python Unicorn, the
[UART replay](tests/linux_rename.py) runs the same ELF twice in emulation.
For a native Linux reference, run `RENAME.ELF` with a fresh, writable
directory as its only argument on a system with i386 support.

```powershell
pwsh -NoProfile -File scripts/build_app.ps1 -LinuxAbi -Source tests/linux_rename.c -Output build/RENAME.ELF
python -B tests/linux_rename.py build/XilianOS.bin build/RENAME.ELF
```

The [standalone file probe](tests/linux_files.c) creates stage2 exclusively
and removes it on success. Run `linux :files /ram` for `i386 files OK` and
`Exit 0`. Use `linux :files /sd/XOSTEST.TXT readonly` for metadata, seek
and read checks on an existing file. The board suite starts at XL32 READY,
runs the same FILES.ELF as WSL Ubuntu and uses a synthetic FAT32 volume.

```powershell
pwsh -NoProfile -File tests/linux_fs.ps1
pwsh -NoProfile -File tests/board.ps1 -Port COM4 -Idt -LinuxProbe
```

### Programmable IDT

The [kernel](kernel/idt.c) checks for 0x80 at port 0x99 and version 1 at
0x9A. Before an ELF launch it loads a 256-entry table with LIDT (limit 2047).
After return or exit it disables all gates and reloads the kernel table.
Older INT 80h bitstreams keep using the fixed gate at 0x400.

`run :idt` temporarily enables additional gates for the [test ELF](apps/idtcheck.c).
It reads SIDT, nests INT 81h inside INT3, exercises both INTO paths and INT FFh,
then writes and exits through INT 80h. Normal launches install only the syscall
gate. An absent gate faults to ROM. Start both checks at XL32 READY.

```powershell
pwsh -NoProfile -File scripts/boot.ps1 -Port COM4 -Test -CheckSD -Idt
pwsh -NoProfile -File tests/board.ps1 -Port COM4 -Idt -LinuxProbe
```

Optional `-LinuxProbe` needs WSL Ubuntu with GNU as, ld and i386 execution.
Ubuntu and XilianOS run the same [entry probe](tests/linux_entry.s) with
quoted arguments. It checks the environment, auxv, register preservation,
ENOSYS, EBADF and EFAULT. A [test-only observer](tests/trace_syscall.c) checks
all six arguments at the kernel dispatcher. The fixture also runs a separate
[write/exit ELF](tests/linux_i386.s) as HELLO.ELF on a synthetic FAT32 disk
through both launch paths. Neither application needs libc.

### INT 80h

With Xilian-32 [8310258](https://github.com/linbufan-create/xilian32/tree/8310258ef0ec74837566d41ba0f2ed94f919a123)
and this kernel, `run :int80` tests the actual `CD 80` opcode. It prints
`INT 80h OK`, writes to stderr, checks brk and deliberately exits with 42.
Use `run :int80 -` for serial input or `run :int80 /ram/note` for a file.
The built-in test checks port 0x99 and reports an unavailable gate on older
hardware. ELF files built with `-Int80` require a compatible bitstream and kernel.

Build with `-Int80` to select the interrupt path in both the app and the bundled
libc. Without this flag the same source uses the legacy indirect call. Start
the board checks at XL32 READY. The first uploads the kernel to SDRAM and
the second uses a synthetic FAT32 disk. Neither updates Flash or the SD kernel.

```powershell
pwsh -NoProfile -File scripts/build_app.ps1 -Int80 -Libc -Source apps/libdemo.c -Output build/LIB80.ELF
pwsh -NoProfile -File scripts/boot.ps1 -Port COM4 -Test -CheckSD -Int80
pwsh -NoProfile -File tests/board.ps1 -Port COM4 -Int80
```

During an ELF launch [app.c](kernel/app.c) enables the INT 80h syscall
gate until the application exits. The CPU saves EIP, CS and arithmetic
flags on the application stack. The handler preserves ECX and EDX, switches
to the kernel stack through the existing dispatcher, then returns by IRETD.
Exit discards the application stack. Both entry paths share all 12 calls.
This is same-level execution without hardware privilege separation.

### Legacy gate and shared ABI

Include [apps/syscall.h](apps/syscall.h) and pass the API pointer from xos_main.
The original v1 fields remain at the same offsets. Applications using the appended
gate require a kernel built with this extension. The earlier ELF-only build cannot
provide it. The gate is an ordinary indirect call on this CPU. It switches back to
the kernel stack without a hardware privilege transition. Only run trusted programs.

The [Linux i386 numbers](https://github.com/torvalds/linux/blob/master/arch/x86/entry/syscalls/syscall_32.tbl)
and [register convention](https://man7.org/linux/man-pages/man2/syscall.2.html)
inform this subset. EAX carries the number and then the result. Native wrappers use EBX, ECX and EDX.
The dispatcher also receives arguments four through six in ESI, EDI and EBP. Errors are negative errno values, with raw brk semantics.

| Number | Wrapper (after the API pointer) | XilianOS behavior |
| --- | --- | --- |
| 1 | xos_exit(status) | Discard the app stack, close files, show signed status and resume the shell |
| 3 | xos_read(fd, buf, count) | Read a line on 0 or up to 4096 bytes per file read. Returns bytes read, 0 at EOF |
| 4 | xos_write(fd, buf, count) | Write to UART on 1 or 2, or write bytes to a writable RAM file |
| 5 | xos_open(path, flags) | Use 0 for read-only, XOS_O_DIRECTORY for directories or RAM flags below. Four shared slots (fd 3 through 6) have independent cursors |
| 6 | xos_close(fd) | Close a descriptor. Slots 0 through 2 stay reserved even after close |
| 10 | xos_unlink(path) | Remove a closed RAM file |
| 19 | xos_lseek(fd, offset, whence) | Return the new signed 32-bit file position relative to start (0), current (1) or end (2) |
| 39 | xos_mkdir(path, mode) | Create a RAM directory. Mode is ignored |
| 40 | xos_rmdir(path) | Remove an empty, closed RAM directory |
| 45 | xos_brk(address) | Return the resulting break. Pass 0 to query. Invalid requests return the old break |
| 106 | xos_stat(path, st) | Fill an XilianOS size/type record and return 0 |
| 141 | xos_getdents(fd, ent) | Return one XilianOS directory record in bytes, or 0 at end |

For RAM files use O_RDONLY, O_WRONLY or O_RDWR with optional O_CREAT, O_EXCL
(with O_CREAT), O_TRUNC or O_APPEND (both require write access). See
[fcntl.h](libc/include/fcntl.h) or the XOS_O_ equivalents for direct syscalls.

The [record layouts](apps/fileabi.h) are specific to XilianOS. Paths are at most
255 bytes before the terminator. Seek past EOF is allowed. The next read returns
zero until the cursor is moved back into the file. Actual FAT chain traversal
is deferred until read and shares its 256-sector I/O budget. A distant seek on
a large fragmented file can therefore succeed and the following read fail with
EIO. A directory step has a 64-sector budget. All handles close at app exit.

The [break](https://man7.org/linux/man-pages/man2/brk.2.html) starts at the
16-byte aligned end of the highest loaded segment, including BSS. The maximum
is 0x780000. Growing the heap zeroes new bytes. Native pointers must fit within the
application image/heap or the application stack and argument region. Checks
on syscall buffers cannot protect memory against direct machine instructions.
Both normal return and explicit exit close descriptors. RAM files remain available.

Stdin accepts up to 63 printable ASCII characters plus newline. Short reads
preserve the unused suffix. The terminal handles the 0x1e-prefixed read prompt
and sends EOT on redirected input exhaustion. Console output drops CR, translates
LF to CRLF and replaces 0x1e with a question mark to protect terminal framing.
Use a loop for file reads and handle short transfers. Ordinary descriptors cannot write to SD.

Common errors include -2 (missing file), -5 (I/O), -9 (invalid descriptor),
-14 (bad buffer), -22 (invalid name), -24 (descriptor limit), -30 (unsupported
open flags), -36 (path too long) and -38 (unknown call). See the
[example and self-test](apps/syscheck.c) and [dispatcher](kernel/syscall.c).

```c
#include "syscall.h"

int xos_main(int argc, const char *const argv[], const struct xos_api *os) {
  if (argc != 2) return 1;
  int fd = xos_open(os, argv[1], 0);
  if (fd < 0) return fd;
  char buf[128];
  int n;
  while ((n = xos_read(os, fd, buf, sizeof buf)) > 0) {
    if (xos_write(os, 1, buf, n) != n) xos_exit(os, 2);
  }
  xos_close(os, fd);
  return n;
}
```

## Build and upload

Use PowerShell 7, NASM, Clang, GNU ar, objcopy, objdump and LLD (or Windows rust-lld).
Use [Xilian-32 at 8310258](https://github.com/linbufan-create/xilian32/tree/8310258ef0ec74837566d41ba0f2ed94f919a123).
Scripts default to C:\Tools\x86_cpu_from_scratch. Pass -Hardware with a different checkout if needed.
The first build downloads [FatFs R0.16 by ChaN](https://elm-chan.org/fsw/ff/) into
build/ff16.zip. [The preparation script](scripts/fatfs.ps1) checks SHA-256 before extracting,
retains upstream notices, enables long filename support with CP437 and keeps
one cluster count division from becoming an unsupported BSF instruction on the compact CPU.
Keep the archive for offline rebuilds. See [LICENSE](LICENSE) and the dependency notices.

```powershell
pwsh -NoProfile -File scripts/build.ps1
```

The output is build/XilianOS.bin. At XL32 READY use the following to build,
upload a temporary kernel, then open the console.

```powershell
pwsh -NoProfile -File scripts/boot.ps1 -Port COM4
```

## Separate SPI NOR kernel slot

The [SPI boot build](docs/spi_boot.md) keeps the first stage and ROM in
the FPGA configuration. The kernel runs in SDRAM. The single-image layout
accepts an XOS1 payload up to 192 KiB at `0x400000`.

The [paired build](docs/spi_boot.md#pair-layout-for-the-cyrene-desktop)
prefers desktop B at `0x420000` and preserves recovery A at `0x400000`.
Each half holds 128 KiB including the 16-byte header. The boot stage checks
the header and CRC32 before handoff. If both images fail it tries SD and then
USB serial. During startup, [select](scripts/select_boot.ps1) A, S or U to
force recovery, SD or the serial ROM. In the running shell use `sdboot` or
`halt`. The temporary upper-only installer requires an exact copy of A and
an erased B. It cannot update an occupied slot.

Connect the keyboard bridge to a running desktop build with
`pwsh -NoProfile -File scripts/boot.ps1 -Port COM4 -Attach -Desktop Menu`.
Press 1 for TUI, 2 for GUI or 3 for the shell. Replace COM4 with your port.

## Embedded Flash boot

This build uses `-ShellOnly -FitProm` to fit the compressed kernel in the FPGA
configuration. It removes unreferenced kernel sections and omits symbols
from embedded applications except the byte-matched ABI probe. The C2 console and framebuffer work without an SD boot file.
Use the separate SPI or UART build for the desktop. The build
commands only produce files. Programming external Flash replaces the startup
configuration. Test the same bitstream in SRAM first and retain a verified
copy of the previous configuration.

```powershell
pwsh -NoProfile -File scripts/build_flash.ps1
pwsh -NoProfile -File tests/embedded.ps1
pwsh -NoProfile -File C:/Tools/x86_cpu_from_scratch/scripts/build_tn20.ps1 -Video -SdWrite -BootImage ./build/embedded.bin
```

Use the [matching hardware SDK](https://github.com/linbufan-create/xilian32/tree/feat/hd-scanout)
with `-SplitSections` and the wider pROM counter. After building,
`python -B tests/compact_uart.py --embedded` checks decompression, CRC,
handoff and Linux ABI probes on the compact RTL without touching Flash. The [build script](scripts/build_flash.ps1)
uses Python 3 and liblz4 in WSL Ubuntu to compress XOS1 into a single
[LZ4 block](https://github.com/lz4/lz4/blob/dev/doc/lz4_Block_format.md).
The ROM verifies the XL33 payload, then the [bootstrap](boot/embedded.c)
unpacks into SDRAM at 0x40000. It verifies the length, address and CRC32
before copying the kernel to 0x2000 via the handoff at 0x80000. Failure
returns to the serial ROM. The C2 configuration permits up to 50 KiB for
the combined stub and compressed image. Check the final memory and timing
reports after each build.

- `halt` returns to XL32 READY. Reload the FPGA or power cycle to boot Flash again.
- `sdboot` starts the trusted /XOSBOOT.BIN on the card, replacing the running
  session and RAMFS. Invalid images leave the shell running. This command
  reads the file without updating the card or the Flash image.
- Omit `-SdWrite` for read-only card hardware. Enabling it preserves the
  existing create-only `save` facility. Booting never invokes it.

## SD kernel boot

The separate SD-first configuration starts a small
[read-only first stage](boot/stage1.c) at 0x2000. This stage reads XOSBOOT.BIN
from the FAT32 root into 0x40000, validates it and copies a short
[handoff routine](boot/handoff.asm) to 0x80000. The routine copies the payload
over the first stage, resets ESP to 0x800000 and jumps to 0x2000. The SDK
startup clears the new BSS. A missing file, read error, invalid header or CRC
failure returns to XL32 READY. Use only trusted cards. CRC detects corruption
and does not authenticate executable code.

In a running kernel, `sdboot` reads the candidate into the idle application
area at 0x100000. A failed read or CRC check leaves the live RAMFS intact.
A successful handoff starts a fresh kernel session.

The [packer](scripts/pack_kernel.py) emits XOS1 magic followed by three
little-endian 32-bit words (load address 0x2000, payload byte length and IEEE
CRC32 of the payload), then the flat kernel. The format caps payloads at
192 KiB and the build checks that BSS ends by 0x40000. The first stage limits
FAT traversal to 1536 sector reads after opening the file. Fragmentation can
therefore affect which files boot. Use Python 3 for packing.

From the OS checkout with the matching hardware branch and Gowin installed:

```powershell
pwsh -NoProfile -File scripts/build_stage1.ps1
pwsh -NoProfile -File scripts/build.ps1 -Pack
pwsh -NoProfile -File C:/Tools/x86_cpu_from_scratch/scripts/build_tn20.ps1 -BootImage ./build/stage1.bin -SdWrite
```

The build generates a .fs file without programming the board. Use Gowin
**SRAM Program** for a temporary configuration. The default without -SdWrite
also boots a prepared SD card but blocks writes. To prepare the card using a
reader, copy build/XOSBOOT.BIN into the FAT32 root with the board off.
Alternatively, with the write-enabled bitstream running and the board at
XL32 READY, create a new file through the board:

```powershell
pwsh -NoProfile -File scripts/provision_sd.ps1 -Install -Port COM4
```

Without -Install this only builds the [temporary provisioning guest](boot/provision.c).
Installation requires an absent XOSBOOT.BIN. Wait for XOSBOOT.BIN VERIFIED and
XL32 READY. Reload the same .fs into SRAM to test automatic startup without a
serial kernel upload. Attach with scripts/boot.ps1 -Port COM4 -Attach.
The halt command returns to the ROM. A power cycle discards an SRAM configuration
and restores whatever was previously programmed in external Flash.

## Creating files on FAT32

The VFS exposes /sd as read-only to applications and ordinary shell commands.
The explicit shell command below copies a nonempty RAM file to a **new** SD root
file. A name collision returns Already exists. There is no overwrite, deletion,
directory creation, append or in-place modification on the card.

```text
write /ram/note XilianOS-SD-test
save /ram/note XOSTEST.TXT
cat /sd/XOSTEST.TXT
```

- Use an uppercase 8.3 name with letters, digits or underscore. The `save` command accepts
  up to 192 KiB plus 16 bytes. Use a backed-up, clean, healthy SDHC/SDXC card
  with an MBR FAT32 partition, two mirrored FATs and root cluster 2 contained
  in one cluster with a free entry. The volume and partition lengths must match.
  Read-only access also works on supported superfloppies. Writes do not.
- [Publication](kernel/sd_publish.h) uses FatFs create-new and sync on an
  [in-memory sector overlay](kernel/sd_overlay.h) in the inactive app arena.
  Full Tang builds reserve 4096 sector slots for the larger environment
  operation. Shell-only builds use 512. The publisher checks file contents,
  existing directory bytes, allocation changes and affected FAT copies
  before physical writes. A fragmented allocation may exceed the overlay
  or scan budget and fail before commit.
- The commit writes data, secondary FAT, primary FAT, advisory FSInfo hints
  if present, then the directory entry. It checks each sector by readback,
  remounts and compares the whole file. A commit error disables further
  publication for the session. Check the card offline before retrying.
  FAT32 does not journal these changes. Removal or power loss can leak clusters,
  split the FAT copies or damage a directory. Never interrupt an active write.
  Trusted native programs retain direct port access on this CPU.

## Board checks

See [SD boot checks](tests/sd_boot.md) for the tested artifacts and limitations.

On a running kernel with a card inserted, run the first test. Omit -Attach at
XL32 READY to upload first. Omit -CheckSD to skip physical media. The test
overwrites the RAM note, checks shell behavior and returns to XL32 READY.
The second test uploads a separate kernel using a synthetic disk in place of SPI.

```powershell
pwsh -NoProfile -File scripts/boot.ps1 -Port COM4 -Attach -Test -CheckSD
pwsh -NoProfile -File tests/board.ps1 -Port COM4
```

[The fixture](tests/fixture.c) exercises a second primary partition, a fragmented
file with CRLF across clusters, prompt-like text, control bytes, an empty file,
a missing path and an injected sector failure. Both tests finish in the loader.
Reload the SRAM bitstream to repeat the SD boot test.
The board fixture also loads four separately linked ELF files, checks a negative exit
status and repeated launches, and rejects invalid and unreadable files. It runs
SYSCHECK.ELF from the fixture to read another file across a cluster boundary.
It checks descriptor exhaustion, exit cleanup, stdin echo, missing files and
injected I/O errors. [LIBTEST.ELF](tests/libc_check.c) checks formatted I/O, heap reuse,
metadata, directory iteration, simultaneous handles, seeks across fragmented data,
EOF, errors and read-only enforcement. On failure its exit code is the source line.
These are synthetic FAT32 sectors on the actual CPU. Run `pwsh -NoProfile -File tests/elf32.ps1`
with host GCC for independent header mutations and segment-copy checks.
The board fixture also exercises mixed mounts, append and cross-block writes,
descriptor cleanup, failed copy cleanup and ELF execution from RAMFS.
Run [the working directory checks](docs/shell.md) for the shell and i386 ABI.
Run `pwsh -NoProfile -File tests/ramfs.ps1` with GCC for full-pool and node
exhaustion, rollback, zero filling and reuse in a host memory array.
After `scripts/build.ps1 -Pack`, run `pwsh -NoProfile -File tests/publish.ps1`
with GCC. The synthetic MBR disk tests the actual FatFs backend, header and CRC
rejection, duplicate names, mismatched FATs, and a failed write at each commit
position. These checks simulate returned I/O failures, not a torn sector or
physical power loss.

---
