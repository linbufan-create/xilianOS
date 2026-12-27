# SPDX-License-Identifier: GPL-3.0-only
"""Boot the i386 desktop and compare packed 320x180 frames across app switches.

This is a functional model of the wide port writes, without VGA timing,
FPGA execution, text-cell sampling, or physical HDMI output.
"""
from hashlib import sha256
from pathlib import Path
import sys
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


def test(kernel):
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
    gui("ui files", "Volumes /ram")
    gui("ui prev", "Volumes /dev")
    gui("ui open", "Folder 1/2")
    folder = gui("ui next", "Folder 2/2")
    gui("ui system", "System")
    restored_folder = gui("ui files", "Folder 2/2")
    gui("ui back", "Volumes /dev")
    gui("ui next", "Volumes /ram")
    gui("ui open", "Folder 1/1")
    gui("ui move 9 28", "Folder 1/1 @9,28")
    first = gui("ui open", "Preview 1/2 @9,28")
    second = gui("ui next", "Preview 2/2 @9,28")
    note = gui("ui note Second page", "Notes")
    step("ui toggle", "UI TUI Notes")
    step("ui system", "UI TUI System")
    gui("ui toggle", "System")
    restored = gui("ui files", "Preview 2/2 @9,28")
    back = gui("ui prev", "Preview 1/2 @9,28")
    gui("ui notes", "Notes")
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
    for a, b in [(folder, restored_folder), (first, back), (second, restored)]:
        if frames[a][0] != frames[b][0]:
            raise AssertionError(f"Pixel mismatch at prompts {a} and {b}")
    if len({frames[i][0] for i in (home, first, second, note, folder)}) != 5:
        raise AssertionError("Expected distinct content across windows and pages")
    if frames[note][0][173*160+30] & 15 != 12:
        raise AssertionError("Missing Files resume marker")
    print("Home SHA256", sha256(frames[home][0]).hexdigest())
    print("XILIANOS I386 DESKTOP RESUME PASS")


if __name__ == "__main__":
    test((Path(sys.argv[1]) if len(sys.argv) > 1 else IMAGE).read_bytes())
