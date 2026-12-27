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


def save_preview(pixels, hardware):
    # Use the same palette and pixel scaling as the USB mirror. Keep Tk
    # optional so headless runs can always perform the frame comparisons.
    import tkinter as tk
    sys.path.insert(0, str(IMAGE.parents[1] / "scripts"))
    from mirror import Scanout
    frame = Scanout(hardware).render("W", pixels)
    directory = Path(tempfile.mkdtemp(prefix="desktop_", dir=IMAGE.parent))
    path = directory / "task-switcher.png"
    window = tk.Tk()
    window.withdraw()
    try:
        photo = tk.PhotoImage(master=window, data=frame, format="PPM")
        photo.write(str(path), format="png")
    finally:
        window.destroy()
    print("Task switcher preview", path)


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
    boot(kernel, tuple(cases), video=video)

    frames = video.frames
    if len(frames) != len(cases)+1:
        raise AssertionError("Missing serial prompt")
    for i, (pixels, count) in enumerate(frames):
        if (pixels is not None) != (i in visible):
            raise AssertionError(f"Unexpected visibility at prompt {i}")
    if not 0 < frames[folder][1] < 28800 or frames[restored_folder][1] != 28800:
        raise AssertionError("Expected a partial redraw followed by a full restoration")
    if any(frames[i][1] for i in [no_window, *unchanged, *blocked]):
        raise AssertionError("An ignored command repainted the desktop")
    if any(not 0 < frames[i][1] < 3600 for i in (wrap_left, wrap_right, cycle)):
        raise AssertionError("Task focus should repaint just two cards")
    if frames[full_cycle][1] != 28800 or frames[cards][0][57*160+30] != 0x77:
        raise AssertionError("Missing full redraw or focus border")
    if len({frames[i][0] for i in (home_cards, wrap_left, cycle)}) != 3:
        raise AssertionError("The three task selections must be distinct")
    for a, b in [(home, no_window), (folder, restored_folder), (first, back), (second, restored),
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
    if hardware is not None:
        save_preview(frames[cards][0], hardware)
    print("XILIANOS I386 DESKTOP RESUME PASS")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("kernel", type=Path, nargs="?", default=IMAGE)
    parser.add_argument("--preview", type=Path, metavar="XILIAN32",
                        help="use this hardware checkout and Tk to save the switcher frame")
    args = parser.parse_args()
    test(args.kernel.read_bytes(), args.preview)
