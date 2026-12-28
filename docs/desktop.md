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
| Tab outside the HD launcher | `ui toggle` | Switch renderers in place |
| F1 | `ui files` | Resume Files from Notes or System, or show Storage |
| F2 / F3 | `ui notes` / `ui system` | Switch directly to Notes or System |
| F4 | `ui desktop` | Hide or restore the foreground window on the wide desktop |
| Ctrl+D | HD USB mirror only | Show the desktop or restore the hidden layout |
| Alt+Left / Right | HD USB mirror only | Focus the left or right window of a split pair |
| Alt+Up (HD Files) | `ui back` | Leave a preview or go up one folder in the USB viewer |
| Ctrl+R (HD folder) | `ui refresh` | Reload the listing in the USB viewer |
| F5 | `ui switch` | Open the wide task switcher or advance to the next card |
| Ctrl+1 / Ctrl+2 / Ctrl+3 | HD USB mirror only | Select Files, Notes or System. Toggle the active task on a fixed panel |
| Ctrl+Tab / Ctrl+Shift+Tab | HD USB mirror only | Hold Ctrl to preview tasks, release to switch, Esc to cancel |
| Ctrl+Shift+Left / Right | HD USB mirror only | Place the active window on the left or right half |
| Ctrl+Shift+Up / Down | HD USB mirror only | Maximize or restore one level |
| F6 | `ui maximize` | Maximize the active HD window or restore its original position |
| F7 / F8 | `ui snap left` / `ui snap right` | Tile the active HD window on the left or right. Repeat to restore it. |
| Ctrl+Space | HD USB mirror only | Open or close the application list |
| Alt+F2 | HD USB mirror only | Open Apps and start typing a search |
| Ctrl+F | HD USB mirror only | Search the open application list |
| Left / Right, Home / End (search draft) | HD USB mirror only | Move the caret one character or jump to the start or end |
| Shift with Left / Right, Home / End or click | HD USB search draft only | Extend or shrink the selection |
| Drag in the search draft | HD USB mirror only | Select text. Hold Shift to keep the original anchor. |
| Ctrl+Left / Ctrl+Right (search draft) | HD USB mirror only | Move by part of a name. Hold Shift to select. |
| Double-click text in the search draft | HD USB mirror only | Select a run of letters and digits or a run of separators |
| Ctrl+A / Ctrl+V (search draft) | HD USB mirror only | Select all / paste a name into the open Apps search |
| Ctrl+C / Ctrl+X (search selection) | HD USB mirror only | Copy / cut the highlighted text to the host clipboard |
| Backspace / Delete (search draft) | HD USB mirror only | Remove the character before or after the caret |
| Ctrl+Backspace / Ctrl+Delete (search draft) | HD USB mirror only | Delete the previous or next part of a name |
| Ctrl+Z / Ctrl+Shift+Z or Ctrl+Y (search draft) | HD USB mirror only | Undo / redo the last edit |
| F9 | `ui apps` | Open or dismiss the HD application launcher |
| F10 | `ui launch` | Run the reviewed program once and display its console output |
| F11 in Apps | `ui find TERM` / `ui find` | Filter the launcher by name or clear the filter |
| Ctrl+Up on an editable HD review | USB viewer only | Recall the last confirmed arguments for that program |
| Ctrl+V on an editable HD review | USB viewer only | Prefill the argument editor from the host clipboard |
| F11 on a program review | `ui args TEXT` / `ui args` | Edit or clear arguments for one launch |
| F12 | `ui output` | Review the last program's output in this HD desktop session |
| Up / Left / W / A | `ui prev` | Previous item or preview page |
| Down / Right / S / D | `ui next` | Next item or preview page |
| Enter or Space | `ui open` | Open the selection |
| Escape or Backspace | `ui back` | Parent folder or previous view |
| Home (outside the HD Apps list) | `ui home` | Open the launcher and leave any saved file view |
| Insert (HD Apps list) | `ui pin` | Pin or unpin the selected favorite |
| Tab (HD Apps list) | `ui favorites` | Switch between all applications and favorites only |
| Ctrl+Up / Ctrl+Down (unfiltered Favorites) | `ui pinup` / `ui pindown` | Move the selected favorite one row up or down |
| Ctrl+R (HD Apps list) | `ui recent` | Switch between all applications and recently launched apps |
| Delete, then Y (Recent) | `ui forget`, then `ui forget all` | Review and clear all recent launches. Escape cancels. |
| Home / End (HD Apps list) | `ui first` / `ui last` | Select the first or last match |
| Page Up / Page Down (HD Apps list) | `ui pageup` / `ui pagedown` | Move four places toward the start or end |
| R | `ui refresh` | Re-read the current directory |
| E | `ui note TEXT` | Replace the volatile note with up to 55 printable ASCII characters |
| Q | `ui exit` | Return to the shell and restore text colors and cursor |

Files lists RAMFS, the FAT32 card and device nodes. The browser reads up to
64 entries per folder with a 271-byte path limit. It previews up to 1,024
bytes of a regular file. It replaces control and non-ASCII bytes with dots.
The browser only reads metadata for devices. It closes files before the next
key. It does not write to any volume. Open a new listing after changing media.

In the HD USB viewer, press **Alt+Up** in a preview to return to its
folder with the file selected. Press again to go to the parent directory.
At a volume root this returns to Storage, where the shortcut stops.
**Ctrl+R** reloads a folder and keeps the same row if it still exists.
It leaves a preview open. In Apps the same chord still opens Recent.
Both Files shortcuts require the active Files stripe on the fixed panel
and ignore held keys while the next frame arrives.

To take a note while reading, open a file and press E. Save the note with
Enter, then press F1 to return to the same preview page. F2 and F3 also
keep the active folder, selected row and preview page when switching directly
between apps. Files uses its cached listing and preview bytes, with no open
file handle. Press Escape from a preview to reload the listing or R in a
folder to refresh. Press F1 inside Files to go straight to Storage. Returning
to Home, the interface menu or the shell ends the saved view.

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

## Wide desktop

### Compact HD panel

| Home | Show desktop |
| --- | --- |
| ![HD launcher and compact panel](display/cyrene-home-hd-24.png) | ![HD wallpaper with the window hidden](display/cyrene-desktop-hd-24.png) |

These 1920x1080 previews come from [i386 kernel replay](../tests/desktop_i386.py)
using the wide scanout palette and integer scaling. They show the new
kernel, independently of any firmware installed on the board. Earlier
captures below show the wider labeled buttons.

The taskbar occupies 10 logical rows instead of 34. At 6x scanout its
height is 60 pixels. Each 4x4 logical icon occupies 24x24 output pixels.
The four glyphs use a folder tab, a note with a red binding, a blue chip
and a terminal prompt. The launcher, Show Desktop, Home list, Apps results,
switcher cards and window icons use the same compact size. Each task keeps
its 60x54 click target. At the USB viewer's 960x540 setting, each glyph
occupies 12x12 pixels. The wallpaper and decorative butterflies are unchanged.

For comparison, the preceding [Home](display/cyrene-home-hd.png) and
[desktop](display/cyrene-desktop-hd.png) captures use 36x36 task icons.
Use `--legacy-icons` with `tests/desktop_i386.py` to check that earlier kernel.
The USB viewer also recognizes the
earlier fixed panel and expanding dock. Switching Home selection
updates two menu rows and two button areas, transferring 2,234 bytes.

Select GUI as usual. If [Xilian-32](https://github.com/linbufan-create/xilian32/blob/feat/hd-scanout/docs/video.md)
reports both 1080p30 and the optional wide plane, the
[renderer](../kernel/ui/wide.c) shows a top bar, a launcher, and a single
foreground window over the sunset landscape. The status ends in `[HD]`.
The bottom panel follows a KDE Plasma-style layout. The four fixed buttons
open Files, Notes, System or Shell. Pink marks the selected favorite and
mint marks the foreground app. A short blue line under Files indicates that
clicking its button will restore a folder or preview. The RAMFS indicator
shows total capacity on Home and the percentage used inside apps. In the
USB viewer, click it for System. Its pacman indicator checks whether
`/ram/bin/pacman` is a regular file with the owner execute bit. The full
loader validates the ELF on launch.
See [staging the pacman client](pacman.md) for the corresponding shell commands.

![System view after staging pacman, replayed from the board drawing buffer](display/pacman-system.png)

With an app open, press **F4** or click the screen button at the far right
of the panel for **Show Desktop**. The window disappears, revealing the
landscape. The screen button turns mint and a short mint line marks the
hidden app. Repeat the action, select that app, click **F4 Restore** in
the top bar, or press Escape or Enter to restore the same window. Files
keeps its selected row and preview page, even in a moved window.

In the HD USB viewer, **Ctrl+D** hides the current window or both
halves of a split pair. Release D and press Ctrl+D again to restore
the same layout. This shortcut requires the active or hidden stripe
on the panel. It leaves the task switcher, launcher, confirmation
cards, program output and unfinished input alone.

In the HD USB viewer, click the task button with the long mint underline
to hide the active window. A split pair hides together. Click the same
button with the short mint line to restore the previous layout. Other
buttons still switch tasks. A double-click sends only the first action,
even if a new frame arrives between presses.

The viewer verifies the indicator and the row above it in the same
captured frame. The expanding dock and known legacy fixed panels keep
their direct F1 to F3 shortcuts. Before an early fixed panel is recognized,
it can look like a current desktop. The viewer sends F4 for a matching
stripe so an unsupported command leaves that window open.

While the window is hidden, the shell reports `UI GUI Desktop Files [HD]`
for Files, with the corresponding name for Notes or System. Row clicks,
drag commands, refresh and navigation keys cannot change the hidden view.
Tab restores the window in text mode. Selecting a different app switches
tasks directly. F4 leaves the launcher, TUI and smaller GUI unchanged.

### Finding and launching applications

Press **F9** or click **XilianOS** in the top bar. The HD launcher lists
Files, Notes, System and eligible programs in `/ram/bin`. Use the arrows
or the mouse wheel to move through four results per page. Press **F11**
or click the search field to filter by part of a name. Matching ignores
ASCII letter case. Exact names appear first, followed by names that start
with the search text, then names that contain it elsewhere. Within each
group the original order stays the same. A short green line marks the
first match in each name. For example, with `echo` installed,
searching for `E` puts `echo` above Files. Submit a blank search or click
**Clear** to restore the full list and its original order. In the serial keyboard interface, WASD also navigates and
**R** refreshes the list.

In the HD list, **Home** and **End** jump to the first or last result.
**Page Up** and **Page Down** move by four positions, stopping at the
nearest end. From the second of seven results, two Page Down presses
select the sixth and then the seventh. The search and sort order stay
in place. These keys only move the selection. Finish editing the filter
before using them. If an older kernel rejects the command, the bridge
reads `ui status` and leaves the list alone.

![Searching for E with echo ranked above Files in the i386 guest](display/launcher-ranking.png)

For a quick search in the HD USB viewer, press **Alt+F2** on Home,
over a window or with the desktop showing. Start typing immediately.
The viewer keeps your draft and caret locally while the board opens Apps. Once
the results list appears, press **Enter** to apply the filter. An early
Enter is ignored. **Esc** discards the draft and leaves the list open.
Press Esc again to return to your previous layout.

If Apps is already open, Alt+F2 focuses the existing list, including
Favorites or Recent. It keeps any unfinished search. Switching focus
away from the viewer cancels the draft. If your host intercepts Alt+F2,
open Apps with **F9** and type in the list.

In the current wide USB viewer, start typing in the Apps list to replace
the search text. Letters and digits, including WASD, R, Q and 1 to 3,
type into the field here. Previous results dim during editing. To fix a
typo, move the caret with **Left** or **Right**, or click in the draft
once Apps opens. **Home** and **End** jump to either end. **Backspace**
removes the character on the left, **Delete** the one on the right.
While editing, Delete leaves Recent alone. Clear empties the draft.
Press Enter to send the whole filter to the board or Esc to discard it.
A blank draft clears the filter on submission. Changing focus cancels
the draft.

Use **Ctrl+A** to select the whole draft, or hold **Shift** while moving
the caret with Left, Right, Home, End or a click. Typing replaces the
highlighted text. Delete or Backspace removes it.

**Ctrl+Left** and **Ctrl+Right** skip adjacent separators (`.`, `_`, `+`,
`-`) and a run of letters and digits in that direction. Hold **Shift** to
extend or shrink the selection from its original anchor. Without Shift,
the first jump collapses an existing selection to the chosen edge.
These keys also work while Alt+F2 opens Apps. Once the list appears,
double-click a name part to select it. For example, double-click `v2`
in `tool-v2` and type `v3` to keep the hyphen and change the version.

Drag from inside the draft to select individual characters. Hold **Shift**
when pressing the mouse button to continue from the current anchor.
Double-click and hold the second press to drag by whole name parts.
Dragging across Clear or the results only changes the selection. Release
to finish selecting, then type to replace it or press **Esc** to cancel
the draft.

**Ctrl+Backspace** and **Ctrl+Delete** remove the same span a jump would
cross, or just the highlighted text if selected. With the caret before
the hyphen in `tool-v2`, press Ctrl+Delete to keep `tool`.

Once Apps opens, select part of the name and press **Ctrl+C** to copy
it to the host clipboard or **Ctrl+X** to cut it. Neither shortcut does
anything without a selection. Copy keeps the selection and edit history.
Cut removes the selection only after the clipboard accepts the text.
If writing fails, the draft stays intact. The host clipboard may already
have been cleared. Undo and redo affect only the draft.

**Ctrl+V** pastes from the host clipboard into the active draft. It
replaces a selection or inserts at the caret. For example,
select `xx` in `xxsed` and paste `mini` to get `minised`. The complete
query must fit in 22 characters and contain only ASCII letters, digits,
periods, underscores, plus signs or hyphens. An empty clipboard, bad
character or oversized paste leaves the draft and selection unchanged.
The viewer ignores clipboard shortcuts while Apps is opening and in
a list with no draft. Press **Enter** to submit the search.

Use **Ctrl+Z** to undo an edit, including Clear or an entire paste.
**Ctrl+Shift+Z** and **Ctrl+Y** redo it. Both restore the caret and
selection without reading the clipboard. Moving the caret preserves
redo, while a new edit discards it. The viewer keeps up to 32 edits
in memory for the current draft, including typing while Alt+F2 opens
Apps. Submitting, cancelling or switching focus clears this history.

Wait for the updated list, then press Enter again to select a result.
Holding Enter through the update cannot open the selected item. Opening a
program still requires a separate confirmation. Typing a search does not
run commands in the shell.

In the HD USB viewer, **Ctrl+Space** opens the launcher over the current
workspace. Press it again to dismiss the list. Your previous layout
returns, including a pair of tiled windows. Each new search session starts
with the full list. Use **Ctrl+F** or **F11** to open the filter dialog
with any pending draft already filled in.
Cancel to keep the previous filter or submit an empty string to clear it.
If an input method intercepts Ctrl+Space, use F9 or the top bar instead.

These shortcuts use the desktop's existing `ui apps` and `ui find` commands.
The viewer suppresses them on legacy docks, while awaiting a new frame and
during task selection, program confirmation or output. Keep using F10 to
run a reviewed program. A held Space cannot confirm a launch.

| Applications | Review before running |
| --- | --- |
| ![HD launcher showing motd installed by pacman](display/applications-ranked.png) | ![Confirmation card showing /ram/bin/motd](display/confirm-launch.png) |

Press Enter or click a row to open a built-in app or review an executable.
The confirmation card shows the absolute path. **Escape** returns to the
list. Press Escape again to restore the previous desktop. Repeated Enter
presses or row clicks cannot run a binary.

### Program arguments

On the HD confirmation card, press **F11** or click **Args** to edit
the arguments for one launch. For example, after installing the
[reviewed ports](aur.md#install-by-name), select `urlencode` and type
`-f /ram/pm.conf`. Give `xdump` the arguments `-w 4 /ram/pm.conf`.
The GUI waits for the program to exit. A filter without a filename may
need input at the PowerShell console.

With the wide viewer focused on an editable confirmation card, **Ctrl+V**
reads one line from the PC clipboard into the argument dialog. Nothing is
sent until you approve the text. Cancel to keep the current arguments.
A long or invalid line is rejected in full. You still need **F10** or
**Run** to launch. Older cards without an Args field cannot paste.

Use **Ctrl+Up** on the same card to reopen the editor with the most recent
arguments confirmed by the board for this program. The viewer keeps up to
eight case-sensitive program names in memory. Entries follow the name even
if you replace the executable, so check its path before running. Canceling
the editor keeps the old text. Submitting a blank and receiving confirmation
forgets one entry. Confirming **Clear Recent** in the viewer or closing the
viewer clears the argument history. No argument history is saved on disk.
In Favorites, Ctrl+Up still moves a pinned entry.

![Argument review for the installed urlencode program](display/launcher-arguments.png)

This preview uses the i386 kernel's 320x180 logical plane at the 3x USB
viewer scale. The same buffer expands 6x for 1920x1080 scanout. To
reproduce both sizes with Unicorn, build the full kernel, pacman and the
three-port bundle, then run `python -B tests/aur_repo.py --desktop --preview C:/Tools/x86_cpu_from_scratch`.

Use at most seven words and 30 characters total. Valid characters are
ASCII letters, digits, `._+/-` and single spaces between words. No shell
expansion or quoting is performed. Canceling the viewer dialog keeps
the draft. Submitting a blank clears it. Invalid input blocks launch until
corrected or cleared. Check the complete path and arguments before pressing
**F10** or clicking **Run**. Recent and pinned entries store no arguments.

For the same review from the serial console, start in `gui` and enter
`ui apps`, `ui find urlencode`, `ui open` and `ui args -f /ram/pm.conf`.
Check for `UI GUI Confirm urlencode Args -f /ram/pm.conf [HD]` before
entering `ui launch`. Use `ui back` to cancel. The pointer command
`ui pick N` selects a visible row from 1 to 4 on the current page.
Older cards without an Args button continue to support argument-free
launches. Only run trusted binaries.

The launcher reads only the top level of `/ram/bin`. It includes regular
files with the owner execute bit and names of 1 to 22 ASCII letters,
digits or characters from `._+-`. Search text uses the same limits.
The kernel rechecks eligibility on confirmation. The loader checks the
ELF itself. No package is installed by opening or refreshing this list.
The launcher requires an updated HD kernel. Other views keep their usual
shortcuts.

### Launcher favorites

Open the HD launcher with **F9**, select a built-in app or a trusted
program from `/ram/bin`, then tap **Insert**. A gold star marks the
favorite. Tap **Insert** again to unpin it. Holding the key in the
serial console can repeat the toggle. From the serial shell,
use `ui pin` with the Apps list open. In the full list, changing a favorite keeps the
selection on the same application and never runs it.

![Notes and uname pinned in the i386 guest launcher](display/launcher-favorites.png)

Clear the search box to see favorites first. By default each group
keeps its original order. During a search the stars remain visible and text
matching takes priority. In the USB viewer, finish editing the filter
before pressing Insert.

Press **Tab** in the HD Apps list or click the gold **Pinned** counter in
the wide USB viewer to see favorites only. Return with **Tab** or click
**Tab All**. In the shell, `ui favorites` toggles the same view.
The search text applies to both lists. Switching back immediately
restores the original selection, even if no favorites match. Moving
to a different favorite selects it in the full list too. Unpinning
the last visible item leaves an empty list. Tab returns to that item
in All. Finish editing a search before switching views.

With at least two favorites, clear the filter and tap **Ctrl+Up** or
**Ctrl+Down** in Favorites. You can also click **Up** or **Down** in the
wide USB viewer, or send `ui pinup` or `ui pindown` over serial. Each
command moves the selected app one row, keeping it selected across page
boundaries. A dimmed button marks the end of the list. Moves never wrap.
The viewer ignores key repeats until release. Tap the keys in the serial
console because holding them there can repeat the move.

After the first move, the same order appears at the top of All.
New favorites go at the end of that group. Unpinning keeps the remaining
order, and removing the last favorite resets the default ordering.
Search ranking and Recent stay independent. A move while filtering has
no effect, even when every favorite matches.

![Favorites view with uname selected and Up available in the i386 guest](display/launcher-pinned.png)

The counter shows how many of the eight slots are in use. At `8/8`,
unpin an app before adding another. Favorites survive a trip to the
shell and clear on reboot. Refreshing the catalog drops missing programs
and files that are no longer executable. The launcher distinguishes
built-ins from RAMFS files and preserves case in filenames. A favorite
records a name, so check the path and trust its current contents before
pressing **F10** to run an external program.

### Recent applications

Press **F9** to open the launcher, then **Ctrl+R** to see up to eight
recent applications. In the wide USB mirror, click **Ctrl+R Recent** on
the toolbar. Press **Ctrl+R** again or click **Ctrl+R All** in the header
to return to all applications. **Tab** still opens Favorites. With Apps
open, `ui recent` provides the same toggle from the serial shell.

![Recently launched wc, id, Notes and Files in the i386 guest](display/launcher-recent.png)

The list records launches from Apps during this session. Opening a
built-in view or running an ELF moves its entry to the top. A program
that returns a nonzero exit code still ran. Browsing results, canceling
a launch or failing to load the ELF adds nothing. Search narrows the
list in time order. Pinning a favorite does not move it in Recent.

Reopening or refreshing the list drops removed or non-executable files.
The launcher remembers exact filenames, so check the path before
confirming a launch if you replaced a file. Restarting clears the list.

### Clearing recent applications

In Recent, finish editing the search and make sure at least one entry
is visible. **Clear filter** restores the full list if a search hides
everything. Press **Delete** or click **Del Clear all** to review the
total number of entries, including any hidden by the search.

![Clear Recent dialog with four entries in the i386 guest](display/launcher-recent-clear.png)

Press **Esc** or click **Esc Cancel** to return to the same selection.
Press **Y** or click **Y Clear all** to forget every recent launch.
Enter, Delete and F10 cannot approve the dialog. This leaves your
search text, favorites, saved output and RAMFS files in place. Launching
another app starts a new history.

In line mode, open Recent with `ui apps` and `ui recent`. Run `ui forget`
and wait for `UI GUI Clear Recent [HD]`. Use `ui back` to cancel or
`ui forget all` to confirm. The confirmation command only works in
this dialog.

### Reviewing program output

After the program returns, the desktop displays its console output and
exit status. If the loader rejects the executable, the window shows the
loader diagnostic. The serial console still receives the original output.

![Output and exit status from the pacman-installed motd program under Unicorn](display/program-output.png)

Press **Enter**, **Escape** or click **Enter Return** to resume the view
you left, including snapped windows and the selected file or preview page.
Press **F12** to review the result again. Neither action reruns the program.
Files keeps its cached view, so press **R** in a folder to see any changes
the program made. Reopening a file checks its current size even if the
folder view is cached. Running another program replaces the saved output.
Exiting to the shell ends the session.

The window opens on the last page. Use the arrows, mouse wheel or **Prev**
and **Next** to read up to six pages of seven 42-column lines each.
**Tail** means older lines have scrolled out. The window treats the console
stream as text, expands tabs and replaces nonprintable bytes with dots.
The serial input prompt and the user's typed response stay out of the
history unless the program itself prints them.
It does not execute terminal escape sequences.

In line mode, the final line after `ui launch` identifies the result.
For example, `UI GUI Output motd 1/1 [HD]` shows page one of one.
Use `ui prev` or `ui next` to page, `ui open` or `ui back` to resume and
`ui output` to reopen the saved page. Older firmware that reports
`UI Shell` still returns to the shell after launch.

### Switching tasks

Press **F5** or click the **Cyrene** label in the top bar to choose Files,
Notes or System. The host keeps its usual Alt+Tab shortcut. The pink border
shows which card Enter will open. A mint square marks the current app. The
cards report the file view or preview page, whether a note is present and
the RAMFS space in use.

![Cyrene task switcher rendered by the i386 kernel under Unicorn](display/task-switcher.png)

This preview comes from the compiled kernel running under Unicorn. The
USB mirror renders the packed pixels with the Xilian-32 RTL palette.
The three cards represent views of the same single-task desktop.

From an app, the switcher highlights the previous app when available.
For example, open a file, press E to take a note, then press F5 and Enter
to resume the file. Repeat F5 and Enter to see the note again. From Home,
the initial selection follows the launcher. The Shell favorite maps to Files
because opening the shell ends the desktop session.

In the **HD USB mirror**, hold **Ctrl** and tap **Tab** to preview that
first choice. Tap Tab again to visit the remaining tasks, or hold Shift
to cycle in reverse. Starting with **Ctrl+Shift+Tab** from an app selects
the other inactive task. From Home it moves one card back from the initial
choice. Release the last Ctrl key to switch. Press **Esc**, click **Esc
Cancel** or move focus away from the mirror to cancel the gesture.

Quick taps work even when the switcher takes a few seconds to arrive.
The mirror combines repeated Tab presses during a readback into a single
net move. It waits for the selected card from the kernel before requesting
Files, Notes or System by name. The gesture cannot confirm a program
launch. It is disabled in Applications, confirmation and output views.

Press **Ctrl+1** for Files, **Ctrl+2** for Notes or **Ctrl+3** for
System. These shortcuts follow the task buttons. When the fixed panel
marks the selected task as active or hidden, its shortcut sends F4 to
show the desktop or restore that task. The earlier expanding dock sends
F1, F2 or F3 even for the current task. Release the digit before pressing
it again. If focus moved to another window before you released it, you
may need to tap and release the digit again. The mirror ignores these
shortcuts during a transfer, in the switcher and on program launch,
confirmation or output screens.

You can also scroll over any **Files**, **Notes** or **System**
button on the bottom panel in the focused HD USB viewer. Scrolling down
cycles from the current task through Files, Notes and System. Scrolling
up reverses the order. The button under the pointer does not affect this order.
At Home, cycling starts from the highlighted item. From Shell, scrolling
down selects Files and scrolling up selects System. The wheel never
selects Shell. Wait for the new frame before scrolling again.

This also works on the early expanding dock. It does not change scrolling
inside a window or the card picker. Dragging, holding Ctrl or Shift,
losing focus or waiting for a new frame disables panel scrolling.

With an early HD desktop the viewer can draw its own Files, Notes and
System picker. It recognizes the expanding dock in a verified frame or
learns that a fixed panel lacks the switcher when `ui switch` returns
the usage text. The preview appears only on the PC. Release Ctrl to
send the selected F1, F2 or F3 shortcut. Escape, clicking or losing
focus cancels this local picker. Files can reopen at the storage view
on these kernels. Plain Tab still changes renderers. In the console
bridge use F5 and Enter on kernels with a native switcher.

To check the older firmware, start at `UI GUI Home Files [HD]` with
the serial port idle, then run
`pwsh -NoProfile -File tests/desktop_dock_live.ps1 -Port COM4`.
The test reads checksummed frames from the board, injects synthetic Tk
events and checks that Ctrl+3 at Home and Ctrl+1 in System agree with
Ctrl+Tab and the panel wheel. For each transition it sends the shortcut's
command once, verifies the new view over the serial bridge and returns to
Home after both checks. A separate click on the
legacy selection must still produce F1 or F3 locally. On the System frame
the test cancels three edge drags by moving focus away and checks that no
placement command escapes the viewer. Physical mouse, keyboard and HDMI
output checks are separate. It also checks that
Ctrl+Shift+Arrow and an auto-repeat with released modifiers send no
placement or navigation command on a known legacy frame.

Use the arrows, WASD, another F5 or the mouse wheel over the cards to move
the border. Press Enter or click a card to switch. Escape or **Esc Cancel**
returns to the exact prior view, including Show Desktop. Row clicks, drag
commands, refresh and F4 cannot change a window behind the switcher.

In line mode, use `ui switch`, `ui prev` or `ui next`, then `ui open` to
confirm or `ui back` to cancel. A status such as `UI GUI Switcher Notes [HD]`
identifies the selection. The switcher requires the updated kernel and HD
graphics. TUI and the smaller GUI retain their normal navigation.

### Maximizing a window

In the HD desktop, press **F6** or double-click the title bar in the USB
mirror. You can also drag a floating window by its title bar to the top
edge of the mirrored image. Release when the pink **Maximize** preview
fills the workspace between the two panels. Press F6
again, double-click the title bar or click **F6 Restore** to put the
window back where you left it. Each app remembers its own size and position
until you exit to the shell.

![Maximized Files with sample RAMFS entries rendered by the i386 kernel under Unicorn](display/maximized-files.png)

Files shows eight entries per page with byte counts. A text preview shows
two pages side by side when available. The arrows still move one page at
a time, so restoring keeps the selected page. Notes uses larger text and
System spreads its readouts over the extra space.

The line command `ui maximize` toggles the same setting. A status such as
`UI GUI Folder 3/9 @max [HD]` shows when it is active. Moving the window
is disabled until you restore it. Show Desktop and the task switcher
ignore F6, as do Home, the interface selector, TUI and the smaller GUI.

### Working side by side

Open a folder or text file and press **F7**. Open Notes with **F2** and
press **F8**. You can now read a file while taking notes with **E**.
Click the other half to give it focus, or use **F1** and **F2**. The
first click on an inactive file list only focuses Files. Click a row
again to open it.

In the HD USB viewer, use **Alt+Left** to focus the left window or
**Alt+Right** to focus the right one. For example, read a file on the
left, press Alt+Right to work in Notes and Alt+Left to return to the
same preview page. Pressing the direction of the active window does
nothing. These keys require a visible pair and the active task stripe.
They cannot move windows, change the selected row or open a file.

Both these shortcuts and Ctrl+D wait for a fresh key press. A held key
cannot repeat the action after a screen update. During a redraw, drag
or task switch the viewer discards the shortcut. Use F1 or F2 to switch
tasks if your host captures Alt+Arrow.

![Files and Notes side by side, rendered by the i386 kernel under Unicorn](display/snapped-windows.png)

In the USB mirror, drag a floating title bar toward either side between
the two panels. Release when the shaded half shows **Snap left** in mint
or **Snap right** in blue. Move back toward the middle to keep floating.
Click **F7** or **F8** on the active title bar to restore the saved
floating position. **F6** temporarily maximizes a tile. Press it again
to return to the same half.

The two tiles each use 160x132 logical pixels. Files shows eight rows or
the current 23-column preview page. Only the focused app accepts input.
The second tile displays cached content without a background process
or an open file. For example, `UI GUI Folder 3/9 @left+Notes [HD]`
means Files has focus on the left and Notes is visible on the right.
An unoccupied half shows the wallpaper.

Snapping one tile to the occupied opposite half swaps the two apps.
Snapping a floating app to an occupied half returns its previous occupant
to floating placement. Show Desktop hides the pair together. Placement
lasts until you leave for the shell. Snap controls require the HD GUI.

### Placing windows with the keyboard

In the HD USB mirror, hold **Ctrl+Shift** and press **Left** or **Right**
to place Files, Notes or System on that side. Press **Up** with the same
modifiers to maximize. Repeating a direction that already matches the
window leaves it in place. The underlying F6, F7 and F8 keys still toggle.

**Ctrl+Shift+Down** restores one level. For example, maximize a left tile,
then press Down with Ctrl+Shift to return to the left half. Release Down,
wait for the new view and press it again with Ctrl+Shift to float the
window at its saved position. Down has no effect on a floating window.
The mirror reads the current placement from each complete frame. The
kernel remembers which layout was active before maximization.

Each press can send at most one of F6, F7 or F8. A held arrow cannot
trigger a second placement or become navigation when a modifier is
released. Presses during a redraw, drag or task switch are discarded.
The shortcuts are inactive on Home, Show Desktop, launcher and output
screens, in TUI and on known legacy panels. Plain arrows still navigate.

### Window menu

In the USB viewer on a current wide desktop, right-click the active
title bar of Files, Notes or System, or press **Alt+F3**. In a split
workspace, focus the desired window first. Click an action, press its
function key or use Up and Down followed by Enter. If the host reserves
Alt+F3, use the mouse.

| Key | Action in the menu |
| --- | --- |
| F6 | Maximize, or restore the previous layout if already maximized |
| F7 | Tile left, or untile a window already on the left |
| F8 | Tile right, or untile a window already on the right |
| F4 | Show the desktop and preserve the current workspace |

Press Esc or click outside the menu to dismiss it. Losing focus or
receiving a new frame also dismisses it. The menu is drawn locally in
the USB viewer. Only the chosen command travels to the board. It does
not appear on HDMI or on legacy panels without placement support.

### Navigating windows

Home and the butterfly open the launcher and end the saved view. From Home,
the butterfly opens the interface selector. Click a launcher entry to open
it directly. Older fixed-panel kernels still use the screen button for Home.

Tab preserves the current selection across graphical and text modes.
The USB mirror accepts clicks on the panel, Tab and Esc.
Click a visible volume or file to open it. Scroll over a list or preview to
change the selection or page. Drag a title bar to move the foreground
window. The outline, shaded target and label exist only in the viewer.
On a current HD panel, hold **Alt** and press the left mouse button
inside a floating Files, Notes or System window to move it from the
point you grabbed. You can release Alt once the drag begins. The same
top and side targets work as for a title bar drag. Pressing a file row
this way leaves it unopened. Tiled and maximized windows, launch cards
and older docks ignore the gesture. If the host intercepts Alt and
the mouse button, use the title bar.

Press Escape or switch away from the viewer to cancel the drag. A new
frame also cancels a pending drag. No action reaches the board until
release. Files, Notes and System keep their own positions until you exit to
the shell. The board redraws the window and reports its position.

The top six logical rows trigger F6. The outer six columns between the
panels trigger F7 or F8. Releasing outside the image keeps the window
floating and limits its position to the workspace. The expanding dock
and early fixed panels identified by the bridge as lacking a task
switcher retain ordinary dragging. If a kernel rejects a placement
command, the bridge reloads the current view.

The equivalent HD commands are `ui move X Y` for the top-left corner
(X from 0 to 108, Y from 14 to 33) and `ui row N` to open a visible row
(1 to 6 on the current page, or 1 to 8 when maximized or tiled). A floating
title bar starts at 21,24. Non-default positions appear as `@X,Y` before
`[HD]`. Both commands require the updated
kernel. An older HD kernel keeps its original keyboard and dock behavior.

The FPGA does not need a mouse controller. There is no window compositor,
concurrent application execution or Linux kernel.

| Earlier welcome screen | Earlier Files screen with host test entries |
| --- | --- |
| ![Welcome screen](display/cyrene-wide.png) | ![Files](display/cyrene-wide-files.png) |

The desktop uses 28,800 bytes for 320x180 pixels with a fixed 16-color
palette. Each byte holds the left index in the high nibble. The hardware
repeats each logical pixel 6x6 for 1920x1080 output at 30 Hz. Applications
retain the original 160x120 RGB332 `/dev/fb0` ABI. Moving within a list or
the panel transfers just the changed rectangles. The single video buffer
can tear on live updates.

The pictures above use [RTL replay](https://github.com/linbufan-create/xilian32/blob/feat/hd-scanout/scripts/run_video_wide.ps1)
of the packed bytes captured by the host's simulated I/O ports. The same
Home frame was compared byte for byte with the board kernel's drawing
buffer. These checks cannot detect a bad cable, physical link or display.
The wide plane has no FPGA RAM read port. `ui dump` returns this software
buffer only while the HD desktop is active. T and P still sample C2 RAM.

See [HD boot](hd_boot.md) for the required builds and recovery keys.
To reproduce the offline previews, choose a new output directory and use
the adjacent hardware checkout. To capture a live wide desktop use the
last command with the actual UART port.

```powershell
pwsh -NoProfile -File tests/ui.ps1 -WideOut build/preview
pwsh -NoProfile -File ../x86_cpu_from_scratch/scripts/run_video_wide.ps1 -Snapshot build/preview/home.bin
pwsh -NoProfile -File scripts/capture.ps1 -Plane Wide -Render -Port COM4
```

## USB display without a monitor

In an interactive PowerShell 7 terminal at the OS checkout, attach to a
running desktop kernel. Change COM4 to the board's port.

```powershell
pwsh -NoProfile -File scripts/boot.ps1 -Port COM4 -Attach -Mirror
```

The [bridge](../scripts/mirror.ps1) uses the existing UART session and the
same [snapshot checksum](../scripts/snapshot.ps1) as the capture tool.
The [viewer](../scripts/mirror.py) needs local Python 3 with Tk and the
matching Xilian-32 checkout for the C2 font and palette. Set `-Hardware`
if the checkout is outside `C:\Tools\x86_cpu_from_scratch`. No network
listener or extra Python packages are used. The window displays C2 at 720x480 with the cursor hidden or the wide
plane at 960x540, with optional 2x enlargement on larger desktops. It reads the active plane on entry
and after each action. The board draws every frame.

Click inside the window to use the keyboard. Use the on-screen shortcuts or
the same keys as above. Wait for the status bar to show the new view before
the next key. A 19,200-byte framebuffer is sent as hex over the serial port,
so a redraw can take several seconds. Start Ctrl+Tab on an idle view.
Other input during a transfer is ignored except for an ongoing Ctrl+Tab
gesture and its cancellation.
Choose Q or close the window to return to the terminal. Type `gui`, `tui` or
`ui` to reopen the viewer. Redirected stdin runs the viewer hidden and
prints a SHA-256 digest of each displayed PPM frame for the board tests.
To avoid the extra serial traffic with an HDMI display, omit `-Mirror` and
use `-Desktop Menu`.

## Tests

```powershell
pwsh -NoProfile -File tests/ui.ps1
pwsh -NoProfile -File tests/ui_board.ps1 -Port COM4 -CheckSD -CheckPixels
pwsh -NoProfile -File tests/mirror.ps1
pwsh -NoProfile -File tests/mirror.ps1 -Port COM4
# On a board running the HD desktop kernel and wide bitstream
pwsh -NoProfile -File tests/ui_board.ps1 -Port COM4 -Wide -CheckPixels
pwsh -NoProfile -File tests/mirror.ps1 -Port COM4 -Wide
```

The host test uses simulated ports. It compares every pixel of the wide
window and panel before and after direct task switches, including a preview
on its second page and a folder with a selection past the first six rows.
The second command expects a running kernel and exercises USB input.
With `-CheckPixels` it reads two full frames and compares their SHA-256
digests after a round trip through the selection list. Omit `-CheckSD`
when no FAT32 card is present.
To exercise the compiled i386 kernel with Unicorn 2.1.4, build a fresh full
kernel and run the [desktop regression](../tests/desktop_i386.py).

```powershell
pwsh -NoProfile -File scripts/build.ps1 -Pack
python -B tests/desktop_i386.py build/XilianOS.bin
```

To export the desktop previews at USB viewer size, supply the path of the
hardware checkout. This optional step uses Python with Tk and saves
`task-switcher.png`, `maximized-files.png`, `snapped-windows.png`,
`applications.png`, `launcher-ranking.png`, `launcher-favorites.png`, `launcher-pinned.png`,
`launcher-recent.png`, `launcher-recent-clear.png`, `confirm-launch.png` and
`program-output.png` in a new directory under `build/`. The test also
feeds eight captured placement
transitions through the USB viewer with synthetic key events. Each
shortcut must select the same command exercised by the kernel. Holding
the key through a second frame must leave the restored layout alone.
Nine task changes use the same frame replay with synthetic wheel events,
including a hidden window, a maximized folder and paired views. Each
pair of scroll events before readback must send exactly one command.
Nine more frame pairs exercise task button clicks on folders, previews,
Notes, System and split windows. The replay checks the F4 command before
readback and suppresses a second click after the new frame arrives.
The same nine transitions check Ctrl+D, including the hide and restore
of a split pair. Six more verify Alt+Left and Alt+Right against the
guest's task keys on split windows, including a round trip from the
second preview page to Notes and back.
Files replay checks Alt+Up and Ctrl+R against guest frames from an
empty subdirectory, a maximized listing, a volume root and split previews.
The launcher replay checks all four navigation keys against the i386
guest. It covers an empty search, a six-item list and five ranked
matches. A held key must not skip another page when the next frame arrives.
The Alt+F2 replay starts five searches from the captured desktop and
tiled windows, with the first character typed before the launcher frame
arrives. It checks that only `F9` and the submitted `FIND` reach the
bridge. A held Enter must never open a result.
Separate host tests edit a draft before and after a delayed Apps frame,
click inside the search field at both viewer scales and hold Delete
across an update to the Recent list. Clipboard tests use mocks to check
copy, cut, paste, failed writes, stale selections and repeated keys.
Drag tests cover reverse selection, Shift, whole name parts, release
outside the field and cancellation on a queued frame or focus loss.
Undo tests cover both selection directions, both redo shortcuts,
the 32-edit limit, focus loss, delayed frames and held keys across
the Clear Recent confirmation.
The favorites replay pins `uname` and Notes, checks that the same screen
returns after leaving for the shell, then unpins both and compares the
restored list to its original frame. Native checks also exercise name
collisions, stale entries and a full list of favorites. The filtered
view replay checks list switching, a search with no pinned matches and
the return to All after removing the last visible favorite. The order
replay moves `uname` above Notes and back. It compares the guest rows,
checks the review card and replays both Ctrl+arrow and pointer input
on the captured frames. Native checks cover crossing a page boundary,
losing an executable and appending a pin after a manual move.
The Recent replay runs `wc` with a nonzero exit, launches `id` twice,
attempts to load an invalid ELF and checks the list after uninstalling
`id`. The mirror test exercises the toolbar action and header hit area.
The clear-history replay covers cancellation, confirmation and reopening
a favorite. The offline sync test clears Recent after launching `motd`,
then compares its saved output pixel for pixel. It also checks the
installed description with `-Qsq`, verifies file fingerprints with
`-Qqkk` and runs the program again.
The desktop regression uses `id` for its application list and confirmation.
The [package walkthrough](pacman.md#offline-repository) uses `motd`.
The `motd` command below produces the Applications image above. These
are guest framebuffer replays, independent of physical HDMI scanout.

```powershell
python -B tests/desktop_i386.py build/XilianOS.bin --preview C:/Tools/x86_cpu_from_scratch
```

This test replays the kernel's wide output port writes into a packed
320x180 frame and takes a snapshot at each shell prompt. It compares an
incremental row selection with a full redraw and switches between Notes,
System and a moved two-page preview. It checks that Show Desktop leaves
the same landscape behind different apps, ignores stale clicks and restores
the original window pixel for pixel. Switcher tests check focus wraparound,
partial updates of the two changed cards, cancellation and previous-app
recall. The guest also checks that selecting a task by name or cancelling
after cycling restores both snapped windows pixel for pixel. The local
mirror tests cover repeated keys across slow frames, reverse cycling,
early release, focus loss, cancellation and stale or unsupported replies.
They also check the three drop targets at both viewer scales, switching
between targets, cancelling a drag and suppressing an accidental second
click on a control behind the preview. The i386 replay starts seven
Alt drags inside real guest frames, then checks three moves, two
maximizations and both side targets against the guest's next command
and frame. The window menu replay uses right-click and Alt+F3 to check
eleven actions against guest frames. They include restoring a maximized
window, cancelling tiling on either side,
swapping sides and showing the desktop. Host checks cover menu bounds,
cancellation and ignoring a late click after the frame changed.
Keyboard tests cover each layout,
one-level restore, repeated keys across frame changes, disabled shortcuts
on older panels and ordinary arrow navigation.
The maximize tests cover restoring a moved window, paired preview
pages, opening the eighth entry and crossing into a short final page.
The split view tests compare the two halves across focus changes and
check swapping, selection updates and restoration after displacement.
The launcher test stages four Linux ELF fixtures with XPM in the emulated
guest. The viewer replays nine filter transitions with inline typing and
the shortcut dialog, including clearing the filter and holding Enter across
a new frame. The guest checks that `echo` ranks above Files, that the last
match remains selectable on page two and that refresh preserves the order.
The native UI test checks mixed-case ties at all three ranks and the
location and length of the underline on both pages. The i386 test launches
programs through `int 0x80`, compares the output of `id` and a missing-argument
error from `wc`, checks their exit codes and verifies pixel-for-pixel
restoration of a split view. The host UI test also covers exact-width lines,
blank lines, tabs, long output, paging and loader diagnostics.

The `E` search image is `launcher-ranking.png` from `desktop_i386.py`.
The `m` search, launch confirmation and output images come from a
separate Unicorn test with `motd` installed by [pacman](pacman.md).
It exports the `m` search as `applications.png` in a fresh build
directory. This page uses that image as `display/applications-ranked.png`
to preserve the earlier screenshot. To reproduce these frames, build the
pacman bootstrap and both `motd` fixtures, then run the
[offline sync test](../tests/pacman_sync.py) with the desktop enabled.

```powershell
pwsh -NoProfile -File scripts/stage_pacman.ps1 -BuildOnly
python -B scripts/pacman_demo.py --motd
python -B tests/pacman_sync.py build/XilianOS.bin --desktop --preview C:/Tools/x86_cpu_from_scratch
```

The model covers software-visible port behavior only.

Use the [capture tool](../scripts/capture.ps1) without `-Demo` to read actual
video RAM. RTL replay checks pixel generation up to the scanout. Verifying
the physical video link requires a monitor.

The [mirror test](../tests/mirror.ps1) checks frame sizes, invalid rows,
checksums, Tk readback, scaling, input gating and note validation. Its
[keyboard test](../tests/desktop_keys.ps1) checks both desktop return
and the older firmware's shell return. A program may print a line that
looks like a desktop status without affecting the next key. With
`-Port`, it attaches without rebooting, selects TUI, switches to GUI and
back, then returns to the shell. The test compares all four displayed
frames to the menu, TUI and GUI images on this page, decoded to raw RGB.
It does not change files or notes.
