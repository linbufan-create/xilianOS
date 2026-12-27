# SPDX-License-Identifier: GPL-3.0-only
"""Boot the i386 desktop and compare packed 320x180 frames across app switches.

This is a functional model of the wide port writes, without VGA timing,
FPGA execution, text-cell sampling, or physical HDMI output.
"""
import argparse
from hashlib import sha256
from pathlib import Path
import sys
import tempfile
from boot_i386 import IMAGE, boot


class Wide:
    def __init__(self):
        self.pixels = bytearray(160 * 180)
        self.on = self.direct = self.full = False
        self.index = self.low = self.count = 0
        self.frames = []

    def read(self, port):
        return {0x3d0: 0xb0, 0x3d2: 0xc2, 0x3d8: int(self.direct),
                0x3dc: 0xd2, 0x3dd: 0xe0 | self.full * 2 | self.on}[port]

    def write(self, port, value):
        if port == 0x3d0 and value in (0, 3, 4, 5, 6, 7, 8):
            if value in (0, 4, 5):
                self.on = False
            if value in (4, 5):
                self.direct = value == 4
        elif 0x3d2 <= port <= 0x3d5 and self.direct:
            return  # Only the wide graphics plane is sampled.
        elif port == 0x3dd:
            if value == 2:
                self.index = self.count = 0
            elif value >= 128 and self.full:
                self.index = (value - 128) * 256 + self.low
                if self.index >= len(self.pixels):
                    raise AssertionError("Wide seek out of range")
            elif value == 1 and self.count == len(self.pixels):
                self.on = self.full = True
            elif value == 0:
                self.on = False
            else:
                raise AssertionError(f"Control {value} after {self.count} bytes")
        elif port == 0x3de:
            self.pixels[self.index] = value
            self.index += 1
            self.count += 1
        elif port == 0x3df:
            self.low = value
        else:
            raise AssertionError(f"Unexpected video write {port:#x} = {value}")

    def prompt(self):
        self.frames.append((bytes(self.pixels) if self.on else None, self.count))
        self.count = 0


def save_previews(switcher, files, split, hardware):
    # Use the same palette and pixel scaling as the USB mirror. Keep Tk
    # optional so headless runs can always perform the frame comparisons.
    import tkinter as tk
    sys.path.insert(0, str(IMAGE.parents[1] / "scripts"))
    from mirror import Scanout
    scan = Scanout(hardware)
    directory = Path(tempfile.mkdtemp(prefix="desktop_", dir=IMAGE.parent))
    window = tk.Tk()
    window.withdraw()
    try:
        for name, filename, pixels in [("Task switcher", "task-switcher.png", switcher),
                                       ("Maximized Files", "maximized-files.png", files),
                                       ("Snapped windows", "snapped-windows.png", split)]:
            path = directory / filename
            photo = tk.PhotoImage(master=window, data=scan.render("W", pixels), format="PPM")
            photo.write(str(path), format="png")
            print(name, "preview", path)
    finally:
        window.destroy()


def test(kernel, hardware=None):
    video = Wide()
    cases = []
    visible = {}

    def step(command, expected):
        cases.append((command, expected))
        # Snapshot zero is taken at the very first shell prompt.
        return len(cases)

    def gui(command, expected):
        i = step(command, "UI GUI " + expected + " [HD]")
        visible[i] = command
        return i

    # Build a two-page preview in the emulated RAMFS. Lines wrap at 23 bytes.
    step("write /ram/book " + "A"*44, "OK")
    for letter in "BCD":
        step("append /ram/book " + letter*44, "OK")
    home = gui("gui", "Home Files")
    no_window = gui("ui desktop", "Home Files")
    home_cards = gui("ui switch", "Switcher Files")
    wrap_left = gui("ui prev", "Switcher System")
    wrap_right = gui("ui next", "Switcher Files")
    cycle = gui("ui switch", "Switcher Notes")
    full_cycle = gui("gui", "Switcher Notes")
    cancel_home = gui("ui back", "Home Files")
    gui("ui files", "Volumes /ram")
    gui("ui prev", "Volumes /dev")
    gui("ui open", "Folder 1/2")
    folder = gui("ui next", "Folder 2/2")
    hide_folder = gui("ui desktop", "Desktop Files")
    unchanged = [gui(cmd, "Desktop Files") for cmd in
                 ("ui next", "ui row 1", "ui move 0 14", "ui refresh", "ui status")]
    show_folder = gui("ui desktop", "Folder 2/2")
    gui("ui switch", "Switcher Notes")
    cancel_folder = gui("ui back", "Folder 2/2")
    gui("ui system", "System")
    restored_folder = gui("ui files", "Folder 2/2")
    gui("ui back", "Volumes /dev")
    gui("ui next", "Volumes /ram")
    gui("ui open", "Folder 1/1")
    gui("ui move 9 28", "Folder 1/1 @9,28")
    first = gui("ui open", "Preview 1/2 @9,28")
    second = gui("ui next", "Preview 2/2 @9,28")
    spread = gui("ui maximize", "Preview 2/2 @max")
    prevent_move = gui("ui move 0 14", "Preview 2/2 @max")
    other_page = gui("ui prev", "Preview 1/2 @max")
    gui("ui next", "Preview 2/2 @max")
    gui("ui desktop", "Desktop Files")
    gui("ui maximize", "Desktop Files")
    after_show = gui("ui desktop", "Preview 2/2 @max")
    gui("ui switch", "Switcher System")
    gui("ui maximize", "Switcher System")
    after_cancel = gui("ui back", "Preview 2/2 @max")
    restore_moved = gui("ui maximize", "Preview 2/2 @9,28")
    hide_preview = gui("ui desktop", "Desktop Files")
    gui("ui switch", "Switcher System")
    cancel_hidden = gui("ui back", "Desktop Files")
    show_preview = gui("ui files", "Preview 2/2 @9,28")
    gui("ui switch", "Switcher System")
    same_app = gui("ui files", "Preview 2/2 @9,28")
    note = gui("ui note Second page", "Notes")
    cards = gui("ui switch", "Switcher Files")
    blocked = [gui(cmd, "Switcher Files") for cmd in
               ("ui move 0 14", "ui row 1", "ui desktop", "ui refresh")]
    recall_preview = gui("ui open", "Preview 2/2 @9,28")
    gui("ui switch", "Switcher Notes")
    recall_note = gui("ui open", "Notes")
    hide_note = gui("ui desktop", "Desktop Notes")
    show_note = gui("ui back", "Notes")
    gui("ui desktop", "Desktop Notes")
    step("ui toggle", "UI TUI Notes")
    step("ui system", "UI TUI System")
    gui("ui toggle", "System")
    gui("ui desktop", "Desktop System")
    restored = gui("ui files", "Preview 2/2 @9,28")
    back = gui("ui prev", "Preview 1/2 @9,28")
    gui("ui notes", "Notes")
    gui("ui desktop", "Desktop Notes")
    gui("ui home", "Home Notes")
    gui("ui files", "Volumes /ram @9,28")
    step("ui exit", "UI Shell")
    step("get", "Second page")
    # Eight more entries plus the book above span two maximized pages.
    for name, body in (("agenda.txt", "08:45 Work on the FPGA demo"),
                       ("board.txt", "Tang Nano 20K"),
                       ("project-notes.md", "Window sizing and navigation"),
                       ("demo.c", "int main(void) { return 0; }"),
                       ("todo.txt", "Read the desktop guide"),
                       ("Welcome.txt", "Welcome to the Cyrene desktop")):
        step(f"write /ram/{name} {body}", "OK")
    step("mkdir /ram/Projects", "OK")
    step("mkdir /ram/Documents", "OK")
    gui("gui", "Home Files")
    gui("ui files", "Volumes /ram")
    gui("ui open", "Folder 1/9")
    gui("ui move 61 15", "Folder 1/9 @61,15")
    gui("ui maximize", "Folder 1/9 @max")
    gui("ui next", "Folder 2/9 @max")
    max_files = gui("ui next", "Folder 3/9 @max")
    max_full = gui("gui", "Folder 3/9 @max")
    gui("ui notes", "Notes")
    gui("ui maximize", "Notes @max")
    gui("ui system", "System")
    gui("ui files", "Folder 3/9 @max")
    gui("ui notes", "Notes @max")
    max_resumed = gui("ui files", "Folder 3/9 @max")
    gui("ui row 8", "Preview 1/1 @max")
    gui("ui back", "Folder 8/9 @max")
    page_two = gui("ui next", "Folder 9/9 @max")
    stale = gui("ui row 2", "Folder 9/9 @max")
    floating = gui("ui maximize", "Folder 9/9 @61,15")
    lone = gui("ui snap left", "Folder 9/9 @left")
    locked = [gui(cmd, "Folder 9/9 @left") for cmd in
              ("ui row 2", "ui move 0 14", "ui snap LEFT", "ui snap left extra")]
    gui("ui note Review the board notes.Confirm the boot path.", "Notes @max")
    gui("ui snap right", "Notes @right+Files")
    left = gui("ui files", "Folder 9/9 @left+Notes")
    gui("ui prev", "Folder 8/9 @left+Notes")
    for i in range(7, 2, -1):
        split = gui("ui prev", f"Folder {i}/9 @left+Notes")
    inactive = gui("ui notes", "Notes @right+Files")
    swapped = gui("ui snap left", "Notes @left+Files")
    gui("ui snap right", "Notes @right+Files")
    refocus = gui("ui files", "Folder 3/9 @left+Notes")
    gui("ui maximize", "Folder 3/9 @max")
    tile_restore = gui("ui maximize", "Folder 3/9 @left+Notes")
    gui("ui desktop", "Desktop Files")
    gui("ui snap right", "Desktop Files")
    show_pair = gui("ui desktop", "Folder 3/9 @left+Notes")
    gui("ui switch", "Switcher Notes")
    gui("ui snap right", "Switcher Notes")
    cancel_pair = gui("ui back", "Folder 3/9 @left+Notes")
    gui("ui row 8", "Preview 1/1 @left+Notes")
    gui("ui back", "Folder 8/9 @left+Notes")
    gui("ui next", "Folder 9/9 @left+Notes")
    gui("ui row 1", "Preview 1/2 @left+Notes")
    last = gui("ui next", "Preview 2/2 @left+Notes")
    gui("ui notes", "Notes @right+Files")
    resumed_page = gui("ui files", "Preview 2/2 @left+Notes")
    gui("ui back", "Folder 9/9 @left+Notes")
    gui("ui system", "System")
    gui("ui snap left", "System @left+Notes")
    displaced = gui("ui files", "Folder 9/9 @61,15")
    gui("ui snap right", "Folder 9/9 @right+System")
    normal = gui("ui snap right", "Folder 9/9 @61,15")
    step("ui exit", "UI Shell")
    gui("gui", "Home Files")
    gui("ui files", "Volumes /ram")
    step("ui exit", "UI Shell")
    boot(kernel, tuple(cases), video=video)

    frames = video.frames
    if len(frames) != len(cases)+1:
        raise AssertionError("Missing serial prompt")
    for i, (pixels, count) in enumerate(frames):
        if (pixels is not None) != (i in visible):
            raise AssertionError(f"Unexpected visibility at prompt {i}")
    if not 0 < frames[folder][1] < 28800 or frames[restored_folder][1] != 28800:
        raise AssertionError("Expected a partial redraw followed by a full restoration")
    if any(frames[i][1] for i in [no_window, prevent_move, stale, *unchanged, *blocked, *locked]):
        raise AssertionError("An ignored command repainted the desktop")
    if any(not 0 < frames[i][1] < 3600 for i in (wrap_left, wrap_right, cycle)):
        raise AssertionError("Task focus should repaint just two cards")
    if frames[full_cycle][1] != 28800 or frames[cards][0][57*160+30] != 0x77:
        raise AssertionError("Missing full redraw or focus border")
    if len({frames[i][0] for i in (home_cards, wrap_left, cycle)}) != 3:
        raise AssertionError("The three task selections must be distinct")
    if not 0 < frames[max_files][1] < 28800 or frames[page_two][1] != 28800:
        raise AssertionError("Expected eight-row partial updates and a full page turn")
    if frames[spread][0] == frames[other_page][0] or frames[spread][0] == frames[second][0]:
        raise AssertionError("Missing page focus or maximized preview")
    if not 0 < frames[split][1] < 28800 or frames[refocus][1] != 28800:
        raise AssertionError("Expected a partial update followed by a full split redraw")

    def half(i, x):
        return b"".join(frames[i][0][y*160+x:y*160+x+80] for y in range(30, 130))

    if (half(lone, 0) != half(left, 0) or half(lone, 80) == half(left, 80) or
            half(left, 80) != half(split, 80) or half(left, 0) == half(split, 0) or
            half(split, 0) != half(inactive, 0) or half(split, 80) != half(inactive, 80) or
            half(swapped, 0) == half(inactive, 0) or half(swapped, 80) == half(inactive, 80)):
        raise AssertionError("Missing or misplaced split window content")
    for a, b in [(home, no_window), (folder, restored_folder), (first, back), (second, restored),
                 (spread, after_show), (spread, after_cancel), (second, restore_moved),
                 (max_files, max_full), (max_files, max_resumed), (page_two, stale),
                 (floating, displaced), (floating, normal), (split, refocus),
                 *[(lone, i) for i in locked],
                 (split, tile_restore), (split, show_pair), (split, cancel_pair),
                 (last, resumed_page),
                 (home_cards, wrap_right), (cycle, full_cycle), (home, cancel_home),
                 (folder, cancel_folder), (hide_preview, cancel_hidden), (second, same_app),
                 (second, recall_preview), (note, recall_note), *[(cards, i) for i in blocked],
                 (folder, show_folder), (second, show_preview), (note, show_note),
                 (hide_folder, hide_preview), *[(hide_folder, i) for i in unchanged]]:
        if frames[a][0] != frames[b][0]:
            raise AssertionError(f"Pixel mismatch at prompts {a} and {b}")
    if len({frames[i][0] for i in (home, first, second, note, folder, hide_folder, hide_note)}) != 7:
        raise AssertionError("Expected distinct content across windows and pages")
    # Hidden apps must leave only the same landscape between the two panels.
    sky = slice(14*160, 146*160)
    if (frames[hide_note][0][sky] != frames[hide_folder][0][sky] or
            frames[hide_note][0][sky] in (frames[home][0][sky], frames[note][0][sky]) or
            frames[hide_note][0][153*160+155] != 0xbb):
        raise AssertionError("Show Desktop retained window pixels or lost the tray highlight")
    if frames[note][0][173*160+30] & 15 != 12:
        raise AssertionError("Missing Files resume marker")
    print("Home SHA256", sha256(frames[home][0]).hexdigest())
    print("Show Desktop SHA256", sha256(frames[hide_preview][0]).hexdigest())
    print("Task switcher SHA256", sha256(frames[cards][0]).hexdigest())
    print("Maximized Files SHA256", sha256(frames[max_files][0]).hexdigest())
    print("Snapped windows SHA256", sha256(frames[split][0]).hexdigest())
    if hardware is not None:
        save_previews(frames[cards][0], frames[max_files][0], frames[split][0], hardware)
    print("XILIANOS I386 DESKTOP RESUME PASS")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("kernel", type=Path, nargs="?", default=IMAGE)
    parser.add_argument("--preview", type=Path, metavar="XILIAN32",
                        help="use this hardware checkout and Tk to save desktop previews")
    args = parser.parse_args()
    test(args.kernel.read_bytes(), args.preview)
