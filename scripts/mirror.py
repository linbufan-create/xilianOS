# SPDX-License-Identifier: GPL-3.0-only
"""Local C2 desktop viewer. The OS on the FPGA owns navigation and drawing."""
from base64 import b64decode
from collections import deque
from functools import lru_cache
from hashlib import sha256
from pathlib import Path
from queue import Empty, SimpleQueue
from threading import Thread
from typing import NamedTuple
import re
import sys
import tkinter as tk
from tkinter import simpledialog

HEADER = b"P6\n720 480\n255\n"
BORDER = bytes(40 * 3)
WIDE_HEADER = b"P6\n960 540\n255\n"
# The two-tone top border of the fixed panel in kernel/ui/wide.c.
PANEL_EDGE = b"\x33"*3 + b"\x77"*10 + b"\x33"*147
APP_KEYS = ("F1", "F2", "F3", "Q")
TASKS = ("Files", "Notes", "System")
TASK_DIGITS = ("1", "2", "3")
SHIFTED_DIGITS = {"exclam": "1", "at": "2", "numbersign": "3",
                  "KP_End": "KP_1", "KP_Down": "KP_2", "KP_Next": "KP_3"}
ARROWS = ("Left", "Right", "Up", "Down")
CTRL_SHIFT = 0x04 | 0x01
ALT = 0x08 | 0x20000  # Mod1 on X11, Alt on Windows.
APP_QUERY = re.compile(r"[A-Za-z0-9._+-]{0,22}")
APP_ARGS = re.compile(r"[A-Za-z0-9._+/-]+(?: [A-Za-z0-9._+/-]+){0,6}")
# Tk calls Page Up and Page Down Prior and Next. Use list-specific
# tokens so a delayed Home cannot reset the underlying workspace.
APP_LIST_KEYS = {"Home": "APP FIRST", "End": "APP LAST", "Insert": "APP PIN",
                 "Prior": "APP PAGEUP", "Next": "APP PAGEDOWN", "Tab": "APP FAVORITES",
                 "Delete": "APP FORGET"}


def filter_boundary(text, cursor, backward):
    # Move and delete across exactly the same part of an application name.
    side = text[:cursor][::-1] if backward else text[cursor:]
    n = re.match(r"[._+-]*[A-Za-z0-9]*", side).end()
    return cursor - n if backward else cursor + n


def channel(n):
    return n << 5 | n << 2 | n >> 1


PIXELS = tuple(bytes((channel(c >> 5), channel(c >> 2 & 7), 85 * (c & 3))) * 4
               for c in range(256))


class Scanout:
    """Render legacy text and RGB332 snapshots or the packed wide desktop."""

    def __init__(self, hardware):
        rtl = Path(hardware) / "fpga/common"
        self.wide_rtl = rtl / "xilian32_video_wide.sv"
        font = (rtl / "xilian32_font.sv").read_text(encoding="ascii")
        video = (rtl / "xilian32_video.sv").read_text(encoding="ascii")
        self.rows = {int(ch): bits.split("_") + ["00000"] for ch, bits in
                     re.findall(r"7'd(\d+):\s*bits_c\s*=\s*35'b([01_]+);", font)}
        self.palette = {int(index or 15): bytes.fromhex(color) for index, color in
                        re.findall(r"(?:4'd(\d+)|default):\s*palette\s*=\s*24'h(\w{6});", video)}
        if (self.rows.keys() != set(range(32, 127)) or self.palette.keys() != set(range(16))
                or any(len(rows) != 8 or any(len(bits) != 5 for bits in rows)
                       for rows in self.rows.values())):
            raise ValueError("Unsupported Xilian-32 font or palette")

    @lru_cache(maxsize=1)
    def wide_pairs(self):
        # Load on demand so older C2 checkouts still work. The USB preview
        # uses half the HDMI scale, with the high nibble on the left.
        rtl = self.wide_rtl.read_text(encoding="ascii")
        colors = {int(index or 15): bytes.fromhex(rgb) * 3 for index, rgb in
                  re.findall(r"(?:4'd(\d+)|default):\s*rgb_o\s*=\s*24'h(\w{6});", rtl)}
        if colors.keys() != set(range(16)):
            raise ValueError("Unsupported Xilian-32 wide desktop palette")
        return tuple(colors[n >> 4] + colors[n & 15] for n in range(256))

    @lru_cache(maxsize=4096)
    def cell(self, ch, attr):
        fg, bg = self.palette[attr & 15], self.palette[attr >> 4]
        return tuple(bg + b"".join(fg if bit == "1" else bg for bit in row) + bg * 2
                     for row in self.rows[ch])

    def render(self, plane, ram):
        frame = bytearray(WIDE_HEADER if plane == "W" else HEADER)
        if plane == "W" and len(ram) == 28800:
            pairs = self.wide_pairs()
            for offset in range(0, len(ram), 160):
                frame.extend(b"".join(pairs[c] for c in ram[offset:offset+160]) * 3)
        elif plane == "P" and len(ram) == 19200:
            for offset in range(0, len(ram), 160):
                row = b"".join(PIXELS[c] for c in ram[offset:offset+160])
                frame.extend((BORDER + row + BORDER) * 4)
        elif plane == "T" and len(ram) == 4800:
            if any(c not in self.rows for c in ram[::2]):
                raise ValueError("Invalid C2 text cell")
            for offset in range(0, len(ram), 160):
                cells = [self.cell(ram[i], ram[i+1]) for i in range(offset, offset+160, 2)]
                for row in zip(*cells):
                    frame.extend((BORDER + b"".join(row) + BORDER) * 2)
        else:
            raise ValueError("Invalid C2 RAM size or plane")
        return bytes(frame)


KEYS = {
    "Up": "UpArrow", "Down": "DownArrow", "Left": "LeftArrow", "Right": "RightArrow",
    "Return": "Enter", "KP_Enter": "Enter", "space": "Spacebar", "Escape": "Escape",
    "BackSpace": "Backspace", "Tab": "Tab", "Home": "Home",
    "KP_1": "1", "KP_2": "2", "KP_3": "3",
    "F1": "F1", "F2": "F2", "F3": "F3", "F4": "F4", "F5": "F5", "F6": "F6",
    "F7": "F7", "F8": "F8", "F9": "F9", "F10": "F10", "F11": "F11",
    "F12": "F12",
}


def key_name(symbol):
    if len(symbol) == 1 and symbol.upper() in "WASDERQTGM123":
        return symbol.upper()
    return KEYS.get(symbol)


class WideView(NamedTuple):
    """Logical coordinates and visible rows of the last complete board frame."""
    page: str
    selected: str
    x: int
    y: int
    rows: int
    panel: bool = False
    maximized: bool = False
    tile: bool = False
    companion_key: str = ""
    output_page: int = 0
    output_pages: int = 0
    dock: bool = False
    favorites_button: bool = False
    recent: bool = False
    pin_up: bool = False
    pin_down: bool = False
    compact: bool = False
    arguments: str = ""
    editable: bool = False
    invalid: bool = False
    program: str = ""

    @classmethod
    def parse(cls, status, ram=None):
        # The compact panel's full scanline takes priority over any
        # old dock-like pixels in the wallpaper.
        compact = ram is not None and ram[170*160:171*160] == PANEL_EDGE
        output = re.fullmatch(r"UI GUI Output [A-Za-z0-9._+-]{1,22} ([1-6])/([1-6]) \[HD\]", status)
        if output:
            i, count = int(output[1]), int(output[2])
            if i > count:
                return None
            return cls("Output", "", 0, 0, 0, True, output_page=i, output_pages=count, compact=compact)
        apps = re.fullmatch(r"UI GUI Apps ([0-9]{1,2})/([0-9]{1,2})( Pinned| Recent)? \[HD\]", status)
        if apps:
            i, count = int(apps[1]), int(apps[2])
            if i > count or count > (8 if apps[3] else 67) or (count and not i):
                return None
            rows = min(4, count - (i-1)//4*4) if count else 0
            # The All view has a clickable Pinned count only when it
            # actually draws the gold P at (145,26). Tab All is always shown.
            start = 26*160+72
            label = (ram is not None and ram[start:start+3] == b"\x1a\xaa\xa1"
                     and ram[start+160:start+163] == b"\x1a\x11\x1a")
            # Look for two buttons separated by a two-pixel PANEL gap.
            # A filtered list or older kernel draws an unbroken RIM card.
            start = 65*160+116
            reorder = (apps[3] == " Pinned" and count > 1 and ram is not None
                       and ram[start:start+12] == b"\x33"*6 + b"\x11" + b"\x33"*5)
            return cls("Apps", "", 0, 0, rows, True, favorites_button=apps[3] == " Pinned" or label,
                       recent=apps[3] == " Recent", pin_up=reorder and i > 1, pin_down=reorder and i < count,
                       compact=compact)
        if status == "UI GUI Clear Recent [HD]":
            return cls("Forget", "", 0, 0, 0, True, compact=compact)
        confirm = re.fullmatch(
            r"UI GUI Confirm ([A-Za-z0-9._+-]{1,22})(?: (Invalid|Args)(?: (.{1,30}))?)? \[HD\]", status)
        if confirm:
            name, mode, args = confirm.groups("")
            if args and (mode != "Args" or not APP_ARGS.fullmatch(args)):
                return None
            return cls("Confirm", "", 0, 0, 0, True, compact=compact, arguments=args,
                       editable=bool(mode), invalid=mode == "Invalid", program=name)
        overlay = re.fullmatch(r"UI GUI (Desktop|Switcher) (Files|Notes|System) \[HD\]", status)
        if overlay:
            return cls(overlay[1], overlay[2], 0, 0, 0, True, compact=compact)
        match = re.fullmatch(
            r"UI GUI (Home (Files|Notes|System|Shell)|Volumes /(?:ram|sd|dev)|"
            r"(?:Folder|Preview) ([0-9]{1,3})/([0-9]{1,3})|Notes|System)"
            r"(?: - [A-Za-z0-9 ]+)?(?: @(0|[1-9][0-9]{0,2}),([0-9]{2})|"
            r" @(max|left|right)(?:\+(Files|Notes|System))?)? \[HD\]", status)
        if not match:
            return None
        title, home, index, count, left, top, layout, companion = match.groups()
        page = title.split()[0]
        # Default position is implicit, including on the original HD firmware.
        x, y = (int(left), int(top)) if left else (21, 24)
        if x > 108 or not 14 <= y <= 33 or (home and (left or layout)):
            return None
        if layout:
            x, y = (160 if layout == "right" else 0), 14
        rows = 3 if page == "Volumes" else 0
        if index:
            current, total = int(index), int(count)
            if current > total or (current == 0 and total) or (page == "Folder" and total > 64):
                return None
            if page == "Folder" and total:
                height = 8 if layout else 6
                rows = min(height, total - (current-1)//height*height)
        selected = home or (page if page in ("Notes", "System") else "Files")
        if companion and (layout == "max" or companion == selected):
            return None
        target = {"Files": "F1", "Notes": "F2", "System": "F3"}.get(companion, "")
        # Legacy HD kernels report the same status but draw an expanding dock.
        fixed = compact or bool(layout) or (ram is not None and ram[146*160:147*160] == PANEL_EDGE)
        # The expanding dock has two solid inset rows from x=88 to 231.
        # Unknown wide frames must not enable keyboard task selection.
        dock = (not compact and ram is not None and
                ram[146*160+44:146*160+116] == bytes(72) and
                ram[147*160+44:147*160+116] == b"\x11"*72)
        if dock and layout:
            return None  # A legacy dock cannot report a tiled or maximized window.
        return cls(page, selected, x, y, rows, fixed, layout == "max",
                   layout in ("left", "right"), target, dock=dock, compact=compact)

    @property
    def can_cycle(self):
        return (self.panel or self.dock) and self.page not in ("Apps", "Confirm", "Forget", "Output")

    @property
    def can_place(self):
        return (self.panel and not self.dock and
                self.page in ("Volumes", "Folder", "Preview", "Notes", "System"))

    def placement_key(self, arrow):
        # These guest keys are toggles. Only aim at a different placement.
        # @max hides the previous side, so the kernel restores it with F6.
        if not self.can_place or arrow not in ARROWS:
            return None
        side = ("F8" if self.x else "F7") if self.tile else None
        if arrow == "Up":
            return None if self.maximized else "F6"
        if arrow == "Down":
            return "F6" if self.maximized else side
        target = "F7" if arrow == "Left" else "F8"
        return None if target == side else target

    def title_bar(self, x, y):
        if self.tile:
            return 0 <= x-self.x < 103 and 14 <= y < 30
        if self.maximized:
            return 0 <= x < 220 and 14 <= y < 30
        return (self.page not in ("Home", "Desktop", "Switcher", "Apps", "Confirm", "Forget", "Output") and
                2 <= x-self.x < 180 and 4 <= y-self.y < 17)

    def floating_at(self, x, y):
        # The 209 x 110 panel in wide.c has clipped corners. Exclude both
        # those pixels and the shadow drawn three pixels down and right.
        if not self.can_place or self.maximized or self.tile:
            return False
        dx, dy = x-self.x, y-self.y
        inset = min(dx, 208-dx)
        return (3 <= dy < 107 and inset >= 0 or 1 <= dy < 109 and inset >= 1 or
                0 <= dy < 110 and inset >= 3)

    def task_slot(self, x, y):
        # A W0 fixed panel still uses fixed coordinates. Only the original
        # dock expands the selected button and moves its neighbors.
        if self.compact:
            if 171 <= y < 180:
                slot, dx = divmod(x-14, 12)
                if 0 <= slot < len(APP_KEYS) and dx < 10:
                    return slot
        elif self.panel:
            if 152 <= y < 175:
                slot, dx = divmod(x-32, 58)
                if 0 <= slot < len(APP_KEYS) and dx < 56:
                    return slot
        elif 150 <= y <= 170:
            left = 90
            for slot, app in enumerate((*TASKS, "Shell")):
                right = left + (68 if self.selected == app else 24)
                if left <= x < right:
                    return slot
                left = right
        return None

    def toggle_slot(self, ram):
        # Require the selected task's mint underline in the same snapshot.
        # The compact mark spans 6 pixels below a guard row. Older fixed
        # panels draw 44 active pixels, or 14 centered when hidden.
        # Unknown panels retain the ordinary F1/F2/F3 action.
        if not (self.can_place or self.page == "Desktop"):
            return None
        slot = TASKS.index(self.selected)
        if self.compact:
            guard = 178*160 + (16 + 12*slot)//2
            start = guard + 160
            mark = b"\x33\xbb\x33" if self.page == "Desktop" else b"\xbb"*3
            if ram[guard:guard+3] == b"\x33"*3 and ram[start:start+3] == mark:
                return slot
            return None
        start = 173*160 + (32 + 58*slot + 6)//2
        mark = "3"*15 + "b"*14 + "3"*15 if self.page == "Desktop" else "b"*44
        if all(ram[i:i+22].hex() == mark for i in (start, start+160)):
            return slot
        return None

    def key(self, x, y):
        if self.page == "Output":
            if 213 <= x <= 261 and 0 <= y <= 13:
                return "Escape"
            if 118 <= y < 134:
                if 27 <= x < 78 and self.output_page > 1:
                    return "LeftArrow"
                if 125 <= x < 176 and self.output_page < self.output_pages:
                    return "RightArrow"
                if 189 <= x < 293:
                    return "Enter"
            return None
        if self.page in ("Apps", "Confirm", "Forget"):
            if 213 <= x <= 261 and 0 <= y <= 13:
                return "Escape"
            if self.page in ("Confirm", "Forget"):
                if 99 <= y < 117:
                    if 48 <= x < 132:
                        return "Escape"
                    if self.page == "Forget" and 201 <= x < 278:
                        return "APP FORGET ALL"
                    if self.editable and 136 <= x < 197:
                        return "F11"
                    if self.page == "Confirm" and not self.invalid and 201 <= x < 272:
                        return "F10"
                return None
            if 230 <= x < 289 and 21 <= y < 38:
                return "Escape"
            if 141 <= x < 209 and 22 <= y < 37:
                if self.recent:
                    return "APP RECENT"
                if self.favorites_button:
                    return "APP FAVORITES"
            if 40 <= y < 56:
                if 31 <= x < 195:
                    return "F11"
                if 202 <= x < 288:
                    return "FIND"
            if self.pin_up and 202 <= x < 244 and 61 <= y < 78:
                return "APP PINUP"
            if self.pin_down and 246 <= x < 288 and 61 <= y < 78:
                return "APP PINDOWN"
            if self.recent and self.rows and 202 <= x < 288 and 61 <= y < 78:
                return "APP FORGET"
            row, dy = divmod(y-61, 18)
            if 31 <= x < 195 and 0 <= row < self.rows and dy < 17:
                return f"PICK {row+1}"
            return None
        if self.panel and self.page != "Switcher" and 0 <= x < 68 and 0 <= y <= 13:
            return "F9"
        if 213 <= x <= 261 and 0 <= y <= 13:
            return "Tab"
        if self.page == "Desktop" and 142 <= x < 202 and 0 <= y <= 13:
            return "F4"
        if self.panel and 142 <= x < 178 and 0 <= y <= 13:
            return "F5"
        if self.page == "Switcher":
            if 57 <= y < 107:
                slot, dx = divmod(x-53, 73)
                if 0 <= slot < 3 and dx < 68:
                    return APP_KEYS[slot]
            if 212 <= x < 272 and 40 <= y < 55:
                return "Escape"
            if 110 <= y < 124:
                if 55 <= x < 97:
                    return "F5"
                if 111 <= x < 129:
                    return "LeftArrow" if x < 120 else "RightArrow"
                if 193 <= x < 265:
                    return "Enter"
            return None  # No clicks on obscured rows or the taskbar.
        if self.tile:
            if 14 <= y < 146 and 0 <= x < 320 and not 0 <= x-self.x < 160:
                return self.companion_key or None
            if 14 <= y < 30:
                if 103 <= x-self.x < 130:
                    return "F8" if self.x else "F7"
                if 130 <= x-self.x < 160:
                    return "Escape"
        elif self.maximized:
            if 14 <= y < 30:
                if 220 <= x < 289:
                    return "F6"
                if 289 <= x < 320:
                    return "Escape"
        elif (self.page not in ("Home", "Desktop") and
              180 <= x-self.x <= 200 and 4 <= y-self.y <= 16):
            return "Escape"
        slot = self.task_slot(x, y)
        if slot is not None:
            return APP_KEYS[slot]
        if self.panel:
            if self.page == "Home" and 12 <= x < 146:
                item, dy = divmod(y-55, 17)
                if 0 <= item < 4 and dy < 16:
                    return APP_KEYS[item]
            if self.compact:
                if 171 <= y < 180:
                    if 2 <= x < 12:
                        return "M" if self.page == "Home" else "Home"
                    if 238 <= x < 306:
                        return "F3"
                    if 308 <= x < 318:
                        return "Home" if self.page == "Home" else "SHOW"
            elif 152 <= y < 175:
                if 4 <= x < 28:
                    return "M" if self.page == "Home" else "Home"
                if 266 <= x < 304:
                    return "F3"
                if 306 <= x < 318:
                    return "Home" if self.page == "Home" else "SHOW"
        row, dy = divmod(y-self.y-(19 if self.maximized or self.tile else 21), 12)
        end = 153 if self.tile else 313 if self.maximized else 203
        if 7 <= x-self.x < end and 0 <= row < self.rows and dy < 11:
            return f"ROW {row+1}"
        return None


def wide_key(status, x, y, ram=None):
    """Map the logical pixels drawn by kernel/ui/wide.c to shell shortcuts."""
    view = WideView.parse(status, ram)
    return view.key(x, y) if view else None


def read_frames(inbox):
    for line in sys.stdin:
        inbox.put(line.rstrip("\r\n"))
    inbox.put(None)


class TaskCycle:
    """One held Ctrl+Tab sequence. Only retain the net movement between frames."""

    def __init__(self, view, reverse):
        self.start = view
        self.origin = None
        self.stride = 1
        self.expected = None
        self.released = self.cancelled = False
        self.dock_view = view if view.dock else None
        if self.dock_view:
            self.expected = view.selected if view.selected in TASKS else "Files"
            self.steps = -1 if reverse else 1
        elif view.page == "Switcher":
            self.steps = -1 if reverse else 1
        elif view.page == "Home":
            self.steps = -1 if reverse else 0
        else:
            # The guest picks the previous task first. With three cards,
            # one more step in that direction picks the other inactive task.
            self.origin = view.selected
            self.steps = 1 if reverse else 0
        self.local_offset = (-1 if reverse else 1) - self.steps

    def advance(self, selected):
        index = TASKS.index(selected)
        if self.origin:
            self.stride = (index - TASKS.index(self.origin)) % len(TASKS) or 1
            self.origin = None
        delta = (self.steps * self.stride) % len(TASKS)
        self.steps = 0
        self.expected = TASKS[(index + delta) % len(TASKS)]
        return delta


class Drop(NamedTuple):
    x: int
    y: int
    width: int = 209
    height: int = 110
    key: str = ""
    label: str = ""
    color: str = "#ffd3fb"


MAXIMIZE = Drop(0, 14, 320, 132, "F6", "Maximize", "#ffcbeb")
SNAP_LEFT = Drop(0, 14, 160, 132, "F7", "Snap left", "#9be9d8")
SNAP_RIGHT = Drop(160, 14, 160, 132, "F8", "Snap right", "#b3c5ef")


class WindowMenu:
    """A local overlay tied to the active window in one verified frame."""
    width, row = 104, 14

    def __init__(self, view, x, y):
        self.view = view
        self.actions = (("Restore" if view.maximized else "Maximize", "F6"),
                        ("Untile" if view.tile and not view.x else "Tile left", "F7"),
                        ("Untile" if view.tile and view.x else "Tile right", "F8"),
                        ("Show desktop", "F4"))
        # Keep the border and shadow on screen at either edge of the title.
        self.x = max(2, min(x, 317-self.width))
        self.y = y+2
        self.selected = None

    def hit(self, x, y):
        index = (y-self.y)//self.row
        if self.x <= x < self.x+self.width and 0 <= index < len(self.actions):
            return index
        return None


class Viewer:
    def __init__(self, root, hardware, check=False):
        self.root = root
        self.scan = Scanout(hardware)
        self.check = check
        self.inbox = SimpleQueue()
        self.busy = True
        self.closing = False
        self.failed = False
        self.last = ""
        self.view = None
        self.toggle_slot = None
        self.launcher_keys = False
        self.opening_search = False  # Alt+F2 is waiting for the first Apps frame.
        self.filter_text = None  # An empty draft is a request to clear the filter.
        self.filter_cursor = self.filter_anchor = 0
        self.filter_drag = None  # Original caret or double-clicked run.
        self.filter_undo = deque(maxlen=32)
        self.filter_redo = deque(maxlen=32)
        self.argument_history = {}  # Exact basenames, confined to this viewer.
        self.pending_arguments = None
        self.window_menu = None
        self.stale_menu = None
        self.drag = None
        self.drag_escape = False
        self.drop_key = ""
        self.cycle = None
        self.controls = set()
        self.held_shortcuts = set()
        self.held_navigation = set()
        self.navigation_release = None
        self.shortcut_release = None
        self.arrows = {}
        self.arrow_release = None
        self.blurred_arrows = set()
        self.block_cycle = False
        self.cancel_click = False
        width, height = root.winfo_screenwidth(), root.winfo_screenheight()
        self.scale = 2 if width >= 1600 and height >= 1180 else 1
        self.wide_scale = 2 if width >= 2000 and height >= 1280 else 1
        bg = "#10172b"
        root.title("XilianOS / Cyrene   -   USB serial")
        root.configure(bg=bg)
        root.resizable(False, False)
        self.status = tk.Label(root, text="Reading C2 video RAM...", anchor="w", bg=bg,
                               fg="#82e6ff", padx=12, pady=6, font=("Consolas", 11))
        self.status.pack(fill="x")
        self.panel = tk.Canvas(root, bd=0, highlightthickness=0, bg="black")
        self.panel.pack()
        self.image = self.panel.create_image(0, 0, anchor="nw")
        self.panel.bind("<Button-1>", self.click)
        self.panel.bind("<Button-3>", self.open_window_menu)
        self.panel.bind("<Double-Button-1>", self.double_click)
        self.panel.bind("<Motion>", self.hover)
        self.panel.bind("<ButtonRelease-1>", self.release)
        root.bind("<MouseWheel>", self.wheel)
        if root.tk.call("tk", "windowingsystem") == "x11":
            self.panel.bind("<Button-4>", self.wheel)
            self.panel.bind("<Button-5>", self.wheel)
        bar = tk.Frame(root, bg=bg, padx=8, pady=8)
        bar.pack(fill="x")
        for name, key in (("1  TUI", "1"), ("2  GUI", "2"), ("M  Menu", "M"),
                          ("Back", "Escape"), ("Open", "Enter"), ("E  Note", "E"), ("Q  Shell", "Q")):
            tk.Button(bar, text=name, command=lambda k=key: self.send(k), takefocus=0,
                      bg="#292846", fg="#ffd3fb", activebackground="#ffd3fb",
                      activeforeground=bg, relief="flat", font=("Consolas", 10),
                      padx=8).pack(side="left", padx=3)
        self.recent_button = tk.Button(bar, text="Ctrl+R Recent", bg="#292846", fg="#9be9d8",
                                       font=("Consolas", 10), cursor="hand2", padx=8, relief="flat",
                                       takefocus=0, command=self.open_recent)
        self.recent_button.bind("<Button-1>", self.open_recent)
        self.recent_button.bind("<Double-Button-1>", lambda event: "break")
        self.hint = tk.Label(bar, bg=bg, fg="#b9ccef", font=("Consolas", 10))
        self.hint.pack(side="right")
        root.protocol("WM_DELETE_WINDOW", self.close)
        root.bind("<KeyPress>", self.key)
        # Ctrl+F may be released inside the filter dialog's toplevel.
        root.bind_all("<KeyRelease>", self.key_release, add="+")
        root.bind("<FocusOut>", self.focus_out)
        root.report_callback_exception = self.error

    def error(self, *exc):
        sys.excepthook(*exc)
        self.failed = True
        self.root.destroy()

    def close(self):
        self.closing = True
        self.argument_history.clear()
        self.pending_arguments = None
        self.cancel_filter()
        self.dismiss_window_menu()
        self.panel.delete("dock-tasks")
        self.cycle = None
        self.cancel_drag()
        self.send("Q")

    def cycle_task(self, reverse):
        if self.cycle:
            if self.cycle.cancelled or self.cycle.released:
                return
            step = -1 if reverse else 1
            self.cycle.steps = (self.cycle.steps + step) % len(TASKS)
        elif (self.busy or self.drag or self.closing or self.block_cycle
              or not self.view or not self.view.can_cycle):
            return
        else:
            self.cycle = TaskCycle(self.view, reverse)
            if not self.cycle.dock_view and self.view.page != "Switcher":
                self.dispatch("F5")
                return
        self.advance_cycle()

    def dock_tasks(self, cycle):
        # Old HD firmware has Files/Notes/System shortcuts but no switcher.
        # Highlight locally, without changing focus on the board before release.
        self.panel.delete("dock-tasks")
        if self.view is not cycle.dock_view or cycle.cancelled:
            self.cycle = None
            self.status.config(text=self.last)
            return
        cycle.advance(cycle.expected)
        s = self.picture.width() // 320
        for i, name in enumerate(TASKS):
            left = (52 + i*73)*s
            active = name == cycle.expected
            self.panel.create_rectangle(left, 77*s, left+70*s, 101*s, tags="dock-tasks",
                                        fill="#ffcbeb" if active else "#242040",
                                        outline="#ffcbeb" if active else "#7761a5", width=s)
            self.panel.create_text(left+35*s, 89*s, text=name, tags="dock-tasks",
                                   fill="#151328" if active else "#fffaff",
                                   font=("Consolas", -7*s, "bold"))
        self.status.config(text="USB viewer   /   Release Ctrl to select, Esc to cancel")
        if cycle.released:
            self.root.after_idle(self.finish_cycle, cycle)

    def advance_cycle(self):
        cycle = self.cycle
        if not cycle or self.busy:
            return
        # Early fixed panels also predate F5. Switch modes only after the
        # bridge confirms the missing command and reads the same view back.
        if (not cycle.dock_view and self.view and self.view.dock and
                cycle.expected is None and self.view == cycle.start._replace(dock=True)):
            cycle.dock_view = self.view
            cycle.origin = None
            cycle.steps += cycle.local_offset
            cycle.expected = self.view.selected if self.view.selected in TASKS else "Files"
        if cycle.dock_view:
            self.dock_tasks(cycle)
            return
        if not self.view or self.view.page != "Switcher":
            # An old kernel may answer F5 with the original desktop.
            self.cycle = None
            return
        task = self.view.selected
        if cycle.cancelled or (cycle.expected and task != cycle.expected):
            self.cycle = None
            self.dispatch(f"TASK {task} CANCEL")
            return
        delta = cycle.advance(task)
        if delta:
            action = "NEXT" if delta == 1 else "PREV"
            self.dispatch(f"TASK {task} {action}")
        elif cycle.released:
            # Let queued focus-loss and Escape events veto a pending release.
            self.root.after_idle(self.finish_cycle, cycle)
        else:
            self.status.config(text=f"{task}   /   Ctrl+Tab to cycle, release Ctrl to select, Esc to cancel")

    def finish_cycle(self, cycle):
        if self.cycle is not cycle or self.busy:
            return
        self.cycle = None
        lost_focus = self.root.focus_displayof() is None
        if cycle.dock_view:
            self.panel.delete("dock-tasks")
            self.status.config(text=self.last)
            if (not lost_focus and not cycle.cancelled and self.view is cycle.dock_view and
                    (self.view.page == "Home" or self.view.selected != cycle.expected)):
                self.dispatch(APP_KEYS[TASKS.index(cycle.expected)])
            return
        if not self.view or self.view.page != "Switcher":
            return
        task = self.view.selected
        action = "CANCEL" if lost_focus or cycle.cancelled or task != cycle.expected else "SELECT"
        self.dispatch(f"TASK {task} {action}")

    def cancel_cycle(self):
        if self.cycle:
            # A held Tab may continue to repeat after the cancel readback.
            self.block_cycle = not self.cycle.released
            self.cycle.cancelled = True
            self.advance_cycle()

    def focus_out(self, event):
        self.controls.clear()
        self.cancel_filter()
        self.dismiss_window_menu(stale=True)
        # Keep shortcut reservations across blur. A held 3 or Space could
        # otherwise exit to the shell after Ctrl was released elsewhere.
        self.blurred_arrows.update(self.arrows)
        self.arrows.clear()
        self.arrow_release = None
        self.drag_escape = False
        self.cancel_drag()
        self.cancel_cycle()

    def key_release(self, event):
        symbol = SHIFTED_DIGITS.get(event.keysym, event.keysym)
        code = getattr(event, "keycode", symbol.lower())
        if code in self.held_navigation:
            self.held_navigation.remove(code)
            self.navigation_release = (code, getattr(event, "time", 0))
        if code in self.held_shortcuts:
            self.held_shortcuts.remove(code)
            self.shortcut_release = (code, getattr(event, "time", 0))
        if event.keysym in ARROWS:
            self.blurred_arrows.discard(event.keysym)
            consumed = self.arrows.pop(event.keysym, None)
            stamp = getattr(event, "time", 0)
            self.arrow_release = (event.keysym, stamp, consumed) if stamp else None
        if event.keysym == "Escape":
            self.drag_escape = False
        if event.keysym in ("Control_L", "Control_R"):
            self.controls.discard(event.keysym)
            if not self.controls:
                self.block_cycle = False
            if self.cycle and not self.controls and not self.cycle.released:
                self.cycle.released = True
                self.advance_cycle()
                return "break"

    def open_recent(self, event=None):
        # This toolbar target is local to the viewer. Never apply a click
        # queued before a frame change or while editing the search text.
        if (self.launcher_keys and self.view.page == "Apps" and not self.view.recent
                and not self.closing and not self.controls and not getattr(event, "state", 0) & (ALT | CTRL_SHIFT)
                and self.filter_text is None and self.inbox.empty() and self.root.focus_displayof()):
            self.send("APP RECENT")
        return "break"

    def panel_chord(self, event, state):
        # Track physical keys even when Shift or Num Lock changes the keysym.
        # X11 may synthesize a same-time release/press pair on auto-repeat.
        symbol = SHIFTED_DIGITS.get(event.keysym, event.keysym)
        code = getattr(event, "keycode", symbol.lower())
        stamp = getattr(event, "time", 0)
        repeat = code in self.held_shortcuts or (stamp and self.shortcut_release == (code, stamp))
        ctrl = state & 4 or self.controls
        digit = key_name(symbol)
        launcher = symbol in ("space", "f", "F")
        paste = state & 4 and symbol in ("v", "V")
        copy_or_cut = ctrl and symbol in ("c", "C", "x", "X")
        select = state & 4 and symbol in ("a", "A") and self.filter_text is not None
        history = ctrl and symbol in ("z", "Z", "y", "Y")
        delete_word = ctrl and symbol in ("BackSpace", "Delete") and self.filter_text is not None
        move_word = ctrl and symbol in ("Left", "Right") and self.filter_text is not None
        recall = state & 4 and symbol == "Up" and self.view and self.view.editable
        recent = ctrl and symbol in ("r", "R")
        desktop = ctrl and symbol in ("d", "D")
        side = state & ALT and symbol in ("Left", "Right")
        parent = state & ALT and symbol == "Up"
        refresh = recent and self.view and self.view.page == "Folder"
        move_pin = (ctrl and symbol in ("Up", "Down") and self.view
                    and self.view.page in ("Apps", "Confirm", "Forget", "Output"))
        # Reserve editing and activation keys through release, including
        # presses rejected during a slow FIND. Leave list arrows repeatable.
        apps = (self.launcher_keys and self.view.page == "Apps"
                and (self.filter_text is not None or move_pin or symbol not in ARROWS))
        list_key = (symbol in APP_LIST_KEYS and self.view
                    and self.view.page in ("Apps", "Confirm", "Forget", "Output"))
        review = self.view and self.view.editable and symbol in ("F10", "F11")
        forget = self.view and self.view.page == "Forget"
        search_chord = symbol == "F2" and state & ALT
        menu_chord = symbol == "F3" and state & ALT
        if (not repeat and not self.opening_search and not search_chord and not desktop
                and not side and not parent and not apps and not forget and not review and not list_key
                and not self.window_menu and not menu_chord and not paste and not copy_or_cut and not history
                and digit not in TASK_DIGITS and not (ctrl and launcher) and not recent and not move_pin):
            # A modifier added while a movement key repeats must not hide
            # the desktop or focus the other pane. Keep plain repeats intact.
            if symbol in ("d", "D", "Left", "Right", "Up", "r", "R", "v", "V",
                          "c", "C", "x", "X", "z", "Z", "y", "Y", "BackSpace", "Delete"):
                self.held_navigation.add(code)
            return False
        self.shortcut_release = None
        self.held_shortcuts.add(code)
        # Never reinterpret a rejected chord or a delayed repeat as a
        # renderer switch or a plain Space (open the selected item).
        if repeat or symbol != event.keysym:
            return True
        if history or delete_word or move_word:
            # Reserve Ctrl+Y even outside a draft. A repeat with Ctrl released
            # must not approve Clear Recent after a delayed frame.
            if (self.filter_text is None or not state & 4 or state & ALT
                    or (state & 1 and not move_word and symbol not in ("z", "Z"))
                    or code in self.held_navigation or (stamp and self.navigation_release == (code, stamp))
                    or symbol in self.arrows or symbol in self.blurred_arrows
                    or self.closing or self.drag or self.cycle or self.window_menu
                    or (not self.opening_search and (not apps or self.busy))
                    or not self.inbox.empty() or self.root.focus_displayof() is None):
                return True
            if move_word:
                self.move_filter(symbol, bool(state & 1), word=True)
            elif delete_word:
                self.replace_filter_selection("", delete=symbol, word=True)
            else:
                self.restore_filter(redo=symbol in ("y", "Y") or bool(state & 1))
            return True
        if paste or recall or select or copy_or_cut:
            # Reserve rejected clipboard chords too. A held key crossing
            # a frame boundary cannot overwrite the host clipboard.
            if (self.view and state & 4 and not state & (ALT | 1)
                    and code not in self.held_navigation and not self.closing
                    and symbol not in self.arrows and symbol not in self.blurred_arrows
                    and not (stamp and self.navigation_release == (code, stamp))
                    and self.inbox.empty() and self.root.focus_displayof() is not None):
                if select:
                    if self.opening_search or (apps and not self.busy):
                        self.edit_filter(self.filter_text, len(self.filter_text), 0)
                elif self.view.editable and (paste or recall):
                    self.send("F11", args_source="paste" if paste else "recall")
                elif (apps and self.filter_text is not None and not self.opening_search
                      and not self.busy and not self.drag and not self.cycle and not self.window_menu):
                    self.filter_clipboard(symbol.lower())
            return True
        if review:
            if not ctrl and not state & (ALT | 1) and not self.closing and self.inbox.empty():
                self.send(symbol)
            return True
        if forget:
            # Reserve held keys through readback. A repeat cannot type into
            # the filter or activate a result when the modal disappears.
            if (not ctrl and not state & (ALT | 1) and not self.closing
                    and self.inbox.empty() and self.root.focus_displayof() is not None):
                if symbol in ("y", "Y"):
                    self.send("APP FORGET ALL")
                elif symbol in ("Escape", "BackSpace", "q", "Q", "3"):
                    self.send(key_name(symbol))
            return True
        if self.opening_search:
            # Accept typing during the UART round trip. Never queue an Enter,
            # a click or a second command for an unconfirmed launcher frame.
            if (not ctrl and not state & ALT and symbol not in ("Return", "KP_Enter")
                    and self.root.focus_displayof() is not None):
                self.filter_key(event)
            return True
        if desktop or side or parent or refresh:
            # Require the same two-row task stripe as the panel toggle.
            # Unlike SHOW, a rejected F4 falls back to reading ui status.
            if (code in self.held_navigation or (stamp and self.navigation_release == (code, stamp))
                    or self.toggle_slot is None or self.window_menu
                    or self.closing or not self.inbox.empty() or self.root.focus_displayof() is None
                    or state & 1 or ((desktop or refresh) and state & ALT)
                    or ((side or parent) and ctrl)):
                return True
            if parent or refresh:
                # A second Back at Storage would leave Files. Only use
                # Back on the confirmed folder or preview and R on a folder.
                if self.toggle_slot == 0 and self.view.page in ("Folder", "Preview"):
                    self.send("Backspace" if parent else "R")
            elif desktop:
                self.send("F4")
            elif self.view.companion_key and symbol == ("Left" if self.view.x else "Right"):
                # Never send F1 to an already focused Files window: that
                # would reopen Storage instead of preserving the preview.
                self.send(self.view.companion_key)
            return True
        if search_chord:
            # Consume rejected chords too. A held F2 must not open Notes
            # when Alt is released or a modal view closes.
            if (self.launcher_keys and not ctrl and not state & 1 and self.filter_text is None
                    and not self.window_menu and not self.busy and not self.closing and not self.drag
                    and not self.cycle and self.inbox.empty() and self.root.focus_displayof() is not None):
                if self.view.page != "Apps":
                    self.send("F9")
                    self.opening_search = True
                self.edit_filter("")
            return True
        if menu_chord:
            # Consume even a rejected chord so releasing Alt while holding
            # F3 cannot switch to System on the next keyboard repeat.
            if not ctrl and not state & 1:
                self.open_window_menu()
            return True
        if self.window_menu:
            # Reserve keys until release, even after the menu has closed.
            # Holding Enter or Escape must not also open a file or go Back.
            if not ctrl and not state & (ALT | CTRL_SHIFT):
                self.window_menu_key(symbol)
            return True
        if (list_key or recent or move_pin) and not apps:
            return True  # W0, program review or output. Consume Home too.
        if apps:
            if (self.busy or self.closing or self.drag or self.cycle or not self.inbox.empty()
                    or self.root.focus_displayof() is None or state & ALT):
                return True
            if move_pin:
                # Adding Ctrl to a held navigation arrow is not a new move.
                if not state & 1 and self.filter_text is None and symbol not in self.arrows:
                    if symbol == "Up" and self.view.pin_up:
                        self.send("APP PINUP")
                    elif symbol == "Down" and self.view.pin_down:
                        self.send("APP PINDOWN")
                return True
            if recent:
                if not state & 1 and self.filter_text is None:
                    self.send("APP RECENT")
                return True
            if list_key and self.filter_text is None:
                if (not ctrl and not state & 1
                        and (symbol != "Delete" or self.view.recent)
                        and (self.view.rows or symbol == "Tab")):
                    self.send(APP_LIST_KEYS[symbol])
                return True
            if not ctrl:
                return self.filter_key(event)
            if not launcher:
                return True
        if not ctrl:
            return False
        if (state & 1 or self.closing or not self.view or self.view.page == "Switcher"
                or self.root.focus_displayof() is None or not self.inbox.empty()):
            return True
        if launcher:
            if self.launcher_keys and not state & ALT:
                self.send("F9" if symbol == "space" else "F11")
        elif self.view.can_cycle:
            slot = TASK_DIGITS.index(digit)
            self.send("F4" if self.toggle_slot == slot else APP_KEYS[slot])
        return True

    def placement_chord(self, event, state):
        arrow = event.keysym
        held = self.arrows.get(arrow)
        # X11 may report auto-repeat as a release and press at the same time.
        if self.arrow_release and self.arrow_release[:2] == (arrow, getattr(event, "time", 0)):
            held = self.arrow_release[2]
        self.arrow_release = None
        chord = state & CTRL_SHIFT == CTRL_SHIFT
        # Reserve even a rejected chord until the arrow comes up. A delayed
        # frame or releasing Ctrl first must not turn a repeat into navigation.
        self.arrows[arrow] = bool(held or chord)
        if not self.arrows[arrow]:
            return False
        if held is None and arrow not in self.blurred_arrows and not self.closing and self.view:
            key = self.view.placement_key(arrow)
            if key:
                self.send(key)  # Rejects busy, dragging and task switching.
        return True

    def key(self, event):
        if event.keysym not in ("Shift_L", "Shift_R"):
            self.filter_drag = None
        if event.keysym in ("Control_L", "Control_R", "Shift_L", "Shift_R"):
            self.blurred_arrows.clear()
        if event.keysym in ("Control_L", "Control_R"):
            if not self.controls:
                self.block_cycle = False
            self.controls.add(event.keysym)
            return
        state = getattr(event, "state", 0)
        if self.panel_chord(event, state):
            return "break"
        if event.keysym in ARROWS and self.placement_chord(event, state):
            return "break"
        if event.keysym in ("Tab", "ISO_Left_Tab") and state & 4:
            self.cycle_task(bool(state & 1) or event.keysym == "ISO_Left_Tab")
            return "break"
        if self.cycle:
            if event.keysym == "Escape":
                self.cancel_cycle()
            return "break"
        if event.keysym == "Escape" and (self.drag or self.drag_escape):
            # Holding Escape after a cancelled drag must not invoke Back.
            self.drag_escape = True
            self.cancel_drag()
            return "break"
        key = key_name(event.keysym)
        if key:
            self.send(key)
            return "break"

    def position(self, event):
        scale = self.picture.width() // 320
        return event.x // scale, event.y // scale

    def cancel_filter(self):
        self.opening_search = False
        self.filter_drag = None
        if self.filter_text is not None:
            self.filter_text = None
            self.filter_cursor = self.filter_anchor = 0
            self.filter_undo.clear()
            self.filter_redo.clear()
            self.panel.delete("app-filter")
            self.status.config(text=self.last)
            self.panel.configure(cursor="")

    def edit_filter(self, text, cursor=0, anchor=None):
        self.filter_text = text
        self.filter_cursor = cursor
        self.filter_anchor = cursor if anchor is None else anchor
        self.cancel_click = True
        self.panel.configure(cursor="")
        self.panel.delete("app-filter")
        # Cover just the search field in wide.c and dim the previous
        # results. The board does not see any keystrokes until Enter.
        s = self.picture.width() // 320
        if not self.opening_search:
            self.panel.create_rectangle(31*s, 61*s, 288*s, 132*s, outline="", fill="#151328",
                                        stipple="gray50", tags="app-filter")
        self.panel.create_rectangle(31*s, 40*s, 195*s, 56*s, outline="#9be9d8",
                                    width=s, fill="#241f40", tags="app-filter")
        font = ("Consolas", -8*s, "bold")
        self.panel.create_text(37*s, 48*s, text=">", anchor="w", fill="#9be9d8",
                               font=font, tags="app-filter")
        caret = 48*s + self.root.tk.call("font", "measure", font, text[:cursor])
        if self.filter_anchor != cursor:
            # A canvas highlight avoids exporting the draft as an X11 selection.
            edge = 48*s + self.root.tk.call("font", "measure", font, text[:self.filter_anchor])
            self.panel.create_rectangle(min(edge, caret), 43*s, max(edge, caret), 53*s,
                                        outline="", fill="#624d9c", tags=("app-filter", "filter-selection"))
        self.panel.create_text(48*s, 48*s, text=text, anchor="w", fill="#fffaff",
                               font=font, tags=("app-filter", "filter-value"))
        self.panel.create_line(caret, 43*s, caret, 53*s, fill="#ffcbeb", width=s,
                               tags=("app-filter", "filter-caret"))
        if self.opening_search:
            self.status.config(text="Opening Apps   /   Type to search, Esc to cancel")
        else:
            keys = ["Ctrl+A All"] if self.filter_anchor == cursor else ["Ctrl+C Copy", "Ctrl+X Cut"]
            keys.append("Ctrl+V Paste")
            if self.filter_undo:
                keys.append("Ctrl+Z Undo")
            if self.filter_redo:
                keys.append("Ctrl+Y Redo")
            keys.extend(("Enter Apply", "Esc Cancel"))
            hint = "Ctrl+Left/Right Jump  " if re.search(r"[._+-]", text) else ""
            self.status.config(text=f"Search {len(text)}/22  " + hint + "  ".join(keys))
            if self.status.winfo_reqwidth() > self.picture.width():
                # Keep the window size stable with large desktop fonts.
                self.status.config(text=f"{len(text)}/22  " + " ".join(k.split()[0] for k in keys))

    def filter_state(self):
        return self.filter_text or "", self.filter_cursor, self.filter_anchor

    def restore_filter(self, redo):
        source, target = self.filter_undo, self.filter_redo
        if redo:
            source, target = target, source
        if source:
            before, after = source.pop()
            target.append((before, after))
            self.edit_filter(*(after if redo else before))

    def move_filter(self, symbol, extend, *, word=False):
        text, cursor, anchor = self.filter_state()
        backward = symbol == "Left"
        if symbol in ("Home", "End"):
            cursor = 0 if symbol == "Home" else len(text)
        elif not extend and cursor != anchor:
            cursor = min(cursor, anchor) if backward else max(cursor, anchor)
        elif word:
            cursor = filter_boundary(text, cursor, backward)
        else:
            cursor = max(0, cursor-1) if backward else min(len(text), cursor+1)
        self.edit_filter(text, cursor, anchor if extend else None)

    def replace_filter_selection(self, value, *, delete=None, word=False):
        if len(value) > 22:
            return False
        before = self.filter_state()
        draft, cursor, anchor = before
        start, end = sorted((cursor, anchor))
        if delete == "Clear":
            start, end = 0, len(draft)
        elif delete and start == end:
            if delete == "BackSpace":
                start = filter_boundary(draft, start, True) if word else max(0, start-1)
            else:
                end = filter_boundary(draft, end, False) if word else min(len(draft), end+1)
        text = draft[:start] + value + draft[end:]
        if not APP_QUERY.fullmatch(text):
            return False
        after = (text, start + len(value), start + len(value))
        if before != after:
            # Cursor movement alone never alters history. A paste is one edit.
            self.filter_undo.append((before, after))
            self.filter_redo.clear()
            self.edit_filter(*after)
        return True

    def clipboard_text(self):
        try:
            return self.root.clipboard_get()
        except (tk.TclError, UnicodeError):
            return ""

    def filter_clipboard(self, key):
        start, end = sorted((self.filter_anchor, self.filter_cursor))
        selection = self.filter_text[start:end]
        if key != "v" and (key not in ("c", "x") or not selection):
            return  # Never clear the clipboard on an empty selection.
        view = self.view
        label = self.panel.find_withtag("filter-value")

        # Tk can dispatch events during clipboard access. Even a replacement
        # draft with identical text must not receive the old cut or paste.
        def current():
            return (self.view is view and not self.closing and self.inbox.empty()
                    and self.root.focus_displayof() is not None
                    and self.panel.find_withtag("filter-value") == label)

        if not label or not current():
            return
        value = ""
        self.busy = True
        try:
            if key == "v":
                value = self.clipboard_text()
            else:
                self.root.clipboard_clear()
                if current():
                    self.root.clipboard_append(selection)
                    value = selection
        except (tk.TclError, UnicodeError):
            pass  # No successful write. Leave the draft and history intact.
        finally:
            if self.view is view:
                self.busy = False
        if self.view is not view:
            return
        if self.closing:
            self.send("Q")
            return
        if not current():
            return
        if key == "v":
            if not value or not self.replace_filter_selection(value):
                self.status.config(text="Paste rejected. Search unchanged. Use 1-22 letters, digits or . _ + -")
        elif not value:
            self.status.config(text="Clipboard write failed. Selection unchanged.")
        elif key == "x":
            self.replace_filter_selection("")
        else:
            self.status.config(text="Selection copied   /   Ctrl+V Paste")

    def filter_key(self, event):
        symbol = event.keysym
        if symbol in ("F9", "F11"):
            return False  # Preserve the launcher toggle and search dialog.
        text = self.filter_text
        char = getattr(event, "char", symbol)
        if len(char) == 1 and APP_QUERY.fullmatch(char):
            self.replace_filter_selection(char)
        elif text is None:
            # Unsupported input from a different layout must not fall
            # through to a physical letter or digit shortcut (Q, 3, ...).
            return len(symbol) == 1 or key_name(symbol) in TASK_DIGITS
        elif symbol == "Escape":
            self.cancel_filter()
        elif symbol in ("Home", "End", "Left", "Right"):
            self.move_filter(symbol, bool(getattr(event, "state", 0) & 1))
        elif symbol in ("BackSpace", "Delete"):
            self.replace_filter_selection("", delete=symbol)
        elif symbol in ("Return", "KP_Enter"):
            self.cancel_filter()
            self.send("FIND " + text if text else "FIND")
        return True

    def window_menu_ready(self):
        return (self.view and self.view.can_place and not self.busy and not self.closing
                and not self.drag and not self.cycle and self.inbox.empty()
                and self.root.focus_displayof() is not None)

    def open_window_menu(self, event=None):
        if self.window_menu:
            self.dismiss_window_menu()
            return
        if (getattr(event, "state", 0) & (ALT | CTRL_SHIFT) or self.controls
                or not self.window_menu_ready()):
            return
        if event is None:
            x, y = self.view.x+6, self.view.y+12
        else:
            x, y = self.position(event)
            if not self.view.title_bar(x, y):
                return
        self.stale_menu = None
        menu = self.window_menu = WindowMenu(self.view, x, y)
        self.cancel_click = True
        self.panel.configure(cursor="")
        s = self.picture.width() // 320
        x0, y0 = menu.x*s, menu.y*s
        x1, y1 = x0+menu.width*s, y0+len(menu.actions)*menu.row*s
        self.panel.create_rectangle(x0+s, y0+s, x1+2*s, y1+2*s, fill="#10172b",
                                    outline="", tags="window-menu")
        self.panel.create_rectangle(x0-s, y0-s, x1, y1, fill="#242040",
                                    outline="#ffcbeb", width=s, tags="window-menu")
        for i, (label, key) in enumerate(menu.actions):
            top = y0+i*menu.row*s
            middle = top+menu.row*s//2
            self.panel.create_rectangle(x0, top, x1-1, top+menu.row*s-1, outline="",
                                        tags=("window-menu", f"menu-row-{i}"))
            for text, x, anchor, color in ((label, x0+6*s, "w", "#fffaff"),
                                           (key, x1-6*s, "e", "#9be9d8")):
                self.panel.create_text(x, middle, text=text, anchor=anchor, fill=color,
                                       font=("Consolas", -8*s, "bold"), tags="window-menu")
        self.status.configure(text=f"{self.view.selected}   /   Up, Down and Enter   /   Esc to cancel")

    def highlight_window_menu(self, index):
        menu = self.window_menu
        if index == menu.selected:
            return
        if menu.selected is not None:
            self.panel.itemconfigure(f"menu-row-{menu.selected}", fill="")
        menu.selected = index
        if index is not None:
            self.panel.itemconfigure(f"menu-row-{index}", fill="#635494")
        self.panel.configure(cursor="hand2" if index is not None else "")

    def dismiss_window_menu(self, index=None, stale=False):
        menu = self.window_menu
        if not menu:
            return
        self.window_menu = None
        if stale:
            self.stale_menu = menu
        self.panel.delete("window-menu")
        self.panel.configure(cursor="")
        self.status.configure(text=self.last)
        if index is not None and self.view is menu.view and self.window_menu_ready():
            self.send(menu.actions[index][1])

    def window_menu_key(self, symbol):
        menu = self.window_menu
        if symbol == "Escape":
            self.dismiss_window_menu()
        elif symbol in ("Up", "Down"):
            delta = 1 if symbol == "Down" else -1
            current = menu.selected if menu.selected is not None else (-1 if delta > 0 else 0)
            self.highlight_window_menu((current+delta) % len(menu.actions))
        elif symbol in ("Return", "KP_Enter") and menu.selected is not None:
            self.dismiss_window_menu(menu.selected)
        else:
            for i, (_, key) in enumerate(menu.actions):
                if key == symbol:
                    self.dismiss_window_menu(i)
                    break

    def destination(self, event):
        x, y = self.position(event)
        # Older fixed panels tagged W0 and the original dock only support
        # movement. A drop outside the image still clamps the floating window.
        if self.view.can_place and 0 <= x < 320:
            if 0 <= y < 6:
                return MAXIMIZE
            if 14 <= y < 146 and x != self.drag[0]+self.view.x:
                if x < 6:
                    return SNAP_LEFT
                if x >= 314:
                    return SNAP_RIGHT
        return Drop(max(0, min(108, x-self.drag[0])), max(14, min(33, y-self.drag[1])))

    def cancel_drag(self, suppress_double=True):
        if self.drag:
            # A second press immediately after a cancelled drag must not
            # maximize the window or activate a control underneath it.
            self.cancel_click = suppress_double
            self.drag = None
            self.drop_key = ""
            self.panel.delete("outline")
            self.panel.delete("drop-label")
            self.panel.configure(cursor="")

    def preview_drop(self, drop):
        s = self.picture.width() // 320
        x, y, width, height = drop.x*s, drop.y*s, drop.width*s, drop.height*s
        self.panel.coords("outline", x, y, x+width-1, y+height-1)
        if self.drop_key == drop.key:
            return
        self.drop_key = drop.key
        self.panel.delete("drop-label")
        self.panel.itemconfigure("outline", outline=drop.color,
                                 fill=drop.color if drop.key else "", stipple="gray25")
        if drop.key:
            cx, cy = x+width//2, y+height//2
            self.panel.create_rectangle(cx-47*s, cy-9*s, cx+47*s, cy+9*s,
                                        outline=drop.color, fill="#151328", tags="drop-label")
            self.panel.create_text(cx, cy, text=f"{drop.label}   {drop.key}",
                                   fill=drop.color, font=("Consolas", -8*s, "bold"),
                                   tags=("drop-label", "drop-caption"))

    def hover(self, event):
        if self.filter_drag is not None:
            if getattr(event, "state", 0) & 0x100:  # Tk Button1Mask
                self.filter_click(event, dragging=True)
                return
            self.filter_drag = None  # Lost release outside the viewer.
        if self.busy or not self.view:
            return
        if self.filter_text is not None:
            key = self.view.key(*self.position(event))
            self.panel.configure(cursor={"FIND": "hand2", "F11": "xterm"}.get(key, ""))
            return
        if self.window_menu:
            self.highlight_window_menu(self.window_menu.hit(*self.position(event)))
            return
        if self.drag:
            # Reuse the target graphics until crossing a region boundary.
            self.preview_drop(self.destination(event))
            return
        x, y = self.position(event)
        if getattr(event, "state", 0) & ALT:
            self.panel.configure(cursor="fleur" if self.can_alt_drag(event, x, y) else "")
            return
        can_drag = not (self.view.maximized or self.view.tile) and self.view.title_bar(x, y)
        key = self.view.key(x, y)
        clickable = key and (not self.cycle or key == "Escape")
        cursor = "fleur" if can_drag else "hand2" if clickable else ""
        self.panel.configure(cursor=cursor)

    def double_click(self, event):
        if self.filter_text is not None:
            self.filter_click(event, double=True)
            return
        # Tk routes the second press here even if Ctrl was released
        # since the first press dismissed the local task picker.
        if self.cancel_click or getattr(event, "state", 0) & ALT:
            return
        if self.cycle and self.cycle.dock_view:
            self.cancel_cycle()
            return
        if self.busy or self.cycle or self.drag or not self.view:
            return
        x, y = self.position(event)
        # A fast reply may already have focused the task from the first
        # press. Never let the second press immediately hide it again.
        if self.view.panel and self.view.task_slot(x, y) is not None:
            return
        if self.view.title_bar(x, y):
            self.send("F6")
        else:
            self.click(event)

    def can_alt_drag(self, event, x, y):
        return (not (event.state & CTRL_SHIFT or self.controls or self.cycle) and
                self.view.floating_at(x, y) and self.root.focus_displayof() is not None)

    def filter_click(self, event, *, double=False, dragging=False):
        state = getattr(event, "state", 0)
        origin = self.filter_drag if dragging else None
        self.filter_drag = None
        if (self.opening_search or self.busy or self.closing or not self.launcher_keys
                or self.view.page != "Apps" or not self.inbox.empty() or self.drag or self.cycle
                or self.window_menu or self.controls or state & (ALT | 4)
                or self.root.focus_displayof() is None):
            return
        # Once pressed inside the draft, dragging across Clear or a result
        # only moves the selection to the nearest text boundary.
        key = "F11" if dragging else self.view.key(*self.position(event))
        if key == "F11":
            # Map the entire field height to the text baseline for hit testing.
            left, y = self.panel.coords("filter-value")
            index = self.panel.index("filter-value", f"@{event.x},{int(y)}")
            if origin is None and not double:
                anchor = self.filter_anchor if state & 1 else index
                origin = (anchor, anchor)
            if double or origin[0] != origin[1]:
                if double and (state & 1 or event.x < left):
                    return
                for run in re.finditer(r"[A-Za-z0-9]+|[._+-]+", self.filter_text):
                    if run.start() <= index < run.end():
                        if double:
                            origin = run.span()
                        index = run.start() if index < origin[0] else run.end()
                        break
                if origin is None:
                    return  # Double click in empty space beyond the name.
            anchor = origin[1] if index < origin[0] else origin[0]
            if (index, anchor) != (self.filter_cursor, self.filter_anchor):
                self.edit_filter(self.filter_text, index, anchor)
            self.filter_drag = origin
            self.panel.configure(cursor="xterm")
        elif not double:
            if key == "FIND":
                self.replace_filter_selection("", delete="Clear")
            else:
                self.cancel_filter()  # Never pick a stale result.

    def click(self, event):
        if self.opening_search:
            return
        if self.filter_text is not None:
            self.filter_click(event)
            return
        if self.stale_menu:
            # A new frame or focus event can arrive ahead of an already
            # queued click. Do not let it pass through the old menu area.
            old, self.stale_menu = self.stale_menu, None
            if old.hit(*self.position(event)) is not None:
                return
        if self.window_menu:
            modified = self.controls or getattr(event, "state", 0) & (ALT | CTRL_SHIFT)
            index = None if modified else self.window_menu.hit(*self.position(event))
            self.dismiss_window_menu(index)
            return
        # Reserve the whole Alt gesture, including the second press of a
        # double-click after Alt is released. Never activate a row or Run.
        alt = bool(getattr(event, "state", 0) & ALT)
        self.cancel_click = alt
        if alt and self.cycle:
            return
        if self.cycle and self.cycle.dock_view:
            self.cancel_click = True
            self.cancel_cycle()
            return
        if self.busy or self.drag or self.closing or not self.view or not self.inbox.empty():
            return
        x, y = self.position(event)
        if alt:
            if not self.can_alt_drag(event, x, y):
                return
        elif self.toggle_slot is not None and self.view.task_slot(x, y) == self.toggle_slot:
            # Use F4 so an older untagged panel that rejects ui desktop
            # keeps the current window. The edge button falls back to Home.
            self.send("F4")
            return
        if alt or (not (self.view.maximized or self.view.tile) and self.view.title_bar(x, y)):
            self.drag = (x-self.view.x, y-self.view.y)
            self.panel.configure(cursor="fleur")
            self.panel.create_rectangle(0, 0, 0, 0, outline="#ffd3fb", width=3, tags="outline")
            self.hover(event)
            return
        key = self.view.key(x, y)
        if self.view.page == "Forget" or key in (
                "APP FAVORITES", "APP RECENT", "APP FORGET", "APP PINUP", "APP PINDOWN"):
            # A double-click may straddle the reply. Cancel overlays an app
            # row, so consume its second press even on a fast readback.
            self.cancel_click = True
            if ((not self.launcher_keys and self.view.page != "Forget")
                    or self.controls or getattr(event, "state", 0) & CTRL_SHIFT
                    or self.root.focus_displayof() is None):
                return
        if key:
            self.send(key)

    def release(self, event):
        if self.filter_drag is not None:
            # Tk may coalesce intermediate motion, so sample the final x too.
            self.filter_click(event, dragging=True)
            self.filter_drag = None
            self.hover(event)
            return
        if self.drag:
            if not self.inbox.empty():
                self.cancel_drag()
                return
            drop = self.destination(event)
            moved = (drop.x, drop.y) != (self.view.x, self.view.y)
            self.cancel_drag(suppress_double=bool(self.cancel_click or drop.key or self.drop_key or moved))
            if drop.key:
                self.send(drop.key)
            elif moved:
                self.send(f"MOVE {drop.x} {drop.y}")

    def wheel(self, event):
        if (self.busy or self.cycle or self.drag or self.closing or self.window_menu
                or self.filter_text is not None or not self.view):
            return
        # Windows may deliver the wheel to a focused widget outside the canvas.
        scale = self.picture.width() // 320
        x = (event.x_root - self.panel.winfo_rootx()) // scale
        y = (event.y_root - self.panel.winfo_rooty()) // scale
        delta = {4: 1, 5: -1}.get(event.num, event.delta)
        if not delta:
            return
        if self.view.can_cycle and self.view.page != "Switcher":
            slot = self.view.task_slot(x, y)
            if slot is not None:
                # Step from the guest selection, not from the hovered button.
                # Never visit Shell: Q would end the desktop session.
                if (slot >= len(TASKS) or self.controls or getattr(event, "state", 0) & CTRL_SHIFT
                        or not self.inbox.empty() or self.root.focus_displayof() is None):
                    return
                current = self.view.selected
                if current in TASKS:
                    target = TASKS.index(current) + (-1 if delta > 0 else 1)
                else:  # Shell highlighted on Home.
                    target = -1 if delta > 0 else 0
                self.send(APP_KEYS[target % len(TASKS)])
                return
        x -= self.view.x
        y -= self.view.y
        if self.view.page == "Output":
            if not (26 <= x < 294 and 41 <= y < 112 and self.view.output_pages > 1):
                return
        elif self.view.page == "Apps":
            if not (31 <= x < 195 and 61 <= y < 132 and self.view.rows):
                return
        elif self.view.page in ("Confirm", "Forget"):
            return
        elif self.view.page == "Switcher":
            if not (53 <= x < 267 and 57 <= y < 107):
                return
        elif self.view.maximized or self.view.tile:
            end = 153 if self.view.tile else 313
            if not (7 <= x < end and 19 <= y < 115 and (self.view.rows or self.view.page == "Preview")):
                return
        elif not (7 <= x < 203 and 21 <= y < 92 and (self.view.rows or self.view.page == "Preview")):
            return
        self.send("UpArrow" if delta > 0 else "DownArrow")

    def send(self, key, *, args_source=None):
        if self.window_menu:
            # A toolbar click dismisses the popup without activating the button.
            self.dismiss_window_menu()
            return
        if self.cycle and key == "Escape":
            self.cancel_cycle()
            return
        # Do not queue stale actions while a frame is still arriving.
        if self.busy or self.cycle or self.drag:
            return
        draft = self.filter_text
        if draft is not None:
            self.cancel_filter()
            if key not in ("F9", "F11"):
                return  # Toolbar buttons dismiss the draft before taking effect.
        if key == "F10" and (not self.view or self.view.page != "Confirm" or self.view.invalid):
            return
        if key == "F11" and not (self.view and (self.view.page == "Apps" or self.view.editable)):
            return
        if key == "E" and self.view and self.view.page in ("Apps", "Confirm", "Forget", "Output"):
            return
        self.busy = True
        self.panel.configure(cursor="")
        if key == "F11" and self.view.editable:
            review = self.view
            initial = review.arguments
            if args_source == "recall":
                initial = self.argument_history.get(review.program)
                if initial is None:
                    self.busy = False
                    self.status.config(text="No saved arguments for this program. Use F11 to edit.")
                    return
            elif args_source == "paste":
                initial = self.clipboard_text()
                # Reject entire input, never trim or forward a partial line.
                if len(initial) > 30 or not APP_ARGS.fullmatch(initial):
                    self.busy = False
                    self.status.config(text="Paste rejected. Arguments unchanged. Use F11 to edit.")
                    return
            value = simpledialog.askstring("Launch arguments", "Up to 7 words, 30 characters total. "
                                           "Use letters, digits, . _ + / - and single spaces. Blank clears.",
                                           parent=self.root, initialvalue=initial)
            # Tk processes other events during a modal dialog. Do not apply
            # the result to a different review, even if its text is identical.
            if self.view is not review:
                return
            if value is None or self.closing or not self.inbox.empty():
                self.busy = False
                self.status.config(text=self.last)
                return
            # Replace malformed input with a fixed rejection. The board will
            # discard old arguments and disable Run until repaired or cleared.
            if value and (len(value) > 30 or not APP_ARGS.fullmatch(value)):
                value = "?"
            else:
                self.pending_arguments = (review.program, value)
            key = "ARGS " + value if value else "ARGS"
        elif key == "F11":
            value = simpledialog.askstring("Applications", "Filter by name (blank clears)",
                                           parent=self.root, initialvalue=draft or "")
            if value is None or not APP_QUERY.fullmatch(value):
                self.busy = False
                self.status.config(text="Filter unchanged   /   " + self.last)
                return
            key = "FIND " + value if value else "FIND"
        elif key == "E":
            value = simpledialog.askstring("Cyrene", "RAM note (1-55 printable ASCII characters)",
                                           parent=self.root)
            if not value or len(value) > 55 or not value.isascii() or not value.isprintable():
                self.busy = False
                self.status.config(text="Note unchanged   /   " + self.last)
                return
            key = "NOTE " + value
        elif key == "APP FORGET ALL" and self.view and self.view.page == "Forget":
            self.argument_history.clear()
        self.dispatch(key)

    def accept_arguments(self):
        # Only the very next frame can acknowledge an edit. Never learn
        # arguments merely by seeing a card when attaching to a board.
        pending, self.pending_arguments = self.pending_arguments, None
        if (not pending or not self.view or not self.view.editable or self.view.invalid
                or self.closing or not self.inbox.empty()
                or pending != (self.view.program, self.view.arguments)):
            return
        name, text = pending
        self.argument_history.pop(name, None)
        if text:
            self.argument_history[name] = text
            if len(self.argument_history) > 8:
                del self.argument_history[next(iter(self.argument_history))]

    def dispatch(self, key):
        self.busy = True
        self.panel.configure(cursor="")
        self.status.config(text="Reading board...   /   " + self.last)
        print(key, flush=True)

    def draw(self, line):
        draft = None
        if self.opening_search:
            draft = self.filter_state(), tuple(self.filter_undo), tuple(self.filter_redo)
        self.cancel_filter()
        self.dismiss_window_menu(stale=True)
        tag, encoded, status = line.split(" ", 2)
        local_tasks = tag == "W0"
        if local_tasks:
            tag = "W"
        ram = b64decode(encoded, validate=True)
        frame = self.scan.render(tag, ram)
        photo = tk.PhotoImage(master=self.root, data=frame, format="PPM")
        scale = self.wide_scale if tag == "W" else self.scale
        self.picture = photo if scale == 1 or self.check else photo.zoom(scale)
        self.cancel_drag()
        self.panel.configure(width=self.picture.width(), height=self.picture.height(), cursor="")
        self.panel.itemconfigure(self.image, image=self.picture)
        self.view = WideView.parse(status, ram) if tag == "W" else None
        if self.view and self.view.compact:
            local_tasks = False
        if local_tasks and self.view and self.view.page == "Forget":
            self.view = None
        if local_tasks and self.view and self.view.page == "Apps":
            self.view = self.view._replace(favorites_button=False, recent=False, pin_up=False, pin_down=False)
        self.toggle_slot = self.view.toggle_slot(ram) if self.view and not local_tasks else None
        self.launcher_keys = bool(self.view and self.view.panel and not local_tasks
                                  and not self.view.dock
                                  and self.view.page not in ("Switcher", "Confirm", "Forget", "Output"))
        if (local_tasks and self.view and self.view.can_cycle and
                self.view.page not in ("Desktop", "Switcher")):
            self.view = self.view._replace(dock=True)
        self.accept_arguments()
        hint = "Arrows / WASD"
        if self.view and self.view.editable:
            hint = "F11 Args  Ctrl+V Paste  "
            if self.view.program in self.argument_history:
                hint += "Ctrl+Up Recall  "
            hint += "Esc Cancel" if self.view.invalid else "F10 Run"
        elif self.view and self.view.page == "Forget":
            hint = "Y Clear all recent apps  /  Esc Cancel"
        elif self.view and self.view.can_place:
            hint = "Ctrl+1/2/3  Ctrl+Tab  Ctrl+Shift+Arrows"
        elif self.view and self.view.can_cycle:
            hint += "  Ctrl+Tab Tasks"
            if self.view.page != "Switcher":
                hint += "  Ctrl+1/2/3"
        self.recent_button.pack_forget()
        if self.launcher_keys:
            if self.view.page == "Apps":
                hint = "Type to filter  Ctrl+F  Ctrl+Space Close"
                if self.view.pin_up or self.view.pin_down:
                    hint = "Ctrl+Up/Down Reorder  Tab All"
                if not self.view.recent:
                    self.recent_button.pack(side="left", padx=3)
            elif self.toggle_slot is not None:
                hint = hint.replace("  ", " ") + " Ctrl+Space Ctrl+D"
            else:
                hint += "  Ctrl+Space Apps"
        self.hint.config(text=hint)
        plane = {"P": "160x120 RGB332", "T": "80x30 ANSI16", "W": "320x180 indexed"}[tag]
        self.last = f"{status[3:]}   /   {plane}   /   USB serial"
        if self.launcher_keys and self.view.page == "Apps":
            self.last = (f"{status[3:]}  /  USB serial  /  Home End PgUp PgDn"
                         "  /  Insert pin/unpin  /  Tab All/Favorites")
        elif self.launcher_keys:
            # Keep the toolbar within the one-times 960px viewport.
            if self.toggle_slot is not None and self.view.companion_key:
                self.last = f"{status[3:]} / Alt+F2 Search / Alt+Left/Right"
            else:
                self.last = f"{status[3:]} / USB serial / Alt+F2 Search"
        files = self.toggle_slot == 0 and self.view.page in ("Folder", "Preview")
        if files:
            self.last = f"{status[3:]}  Alt+Up Parent"
            if self.view.page == "Folder":
                self.last += "  Ctrl+R Refresh"
            if " - " not in status:
                self.last += "  Alt+F2 Search"
            if self.view.companion_key:
                self.last += "  Alt+Left/Right"
        if self.view and self.view.can_place and not (self.view.maximized or self.view.tile):
            self.last += " / Alt+Drag"
        if self.view and self.view.can_place:
            self.last += "  Right-click title" if files else " / Right-click title or Alt+F3"
        self.status.configure(text=self.last)
        self.busy = False
        # Only transfer a draft to the expected, unfiltered first page.
        # Never attach text to stale, legacy or modal replies.
        if (draft is not None and self.launcher_keys and self.view.page == "Apps"
                and re.fullmatch(r"UI GUI Apps 1/[1-9][0-9]? \[HD\]", status)
                and not self.closing and self.inbox.empty() and self.root.focus_displayof() is not None):
            state, undo, redo = draft
            self.filter_undo.extend(undo)
            self.filter_redo.extend(redo)
            self.edit_filter(*state)
        if self.check:
            pixels = self.root.tk.call(photo, "data", "-format", "PPM")
            if frame != pixels:
                raise ValueError("Tk pixel readback mismatch")
            print("C2", sha256(frame).hexdigest(), flush=True)
        elif self.closing:
            self.send("Q")
        elif self.cycle:
            self.advance_cycle()

    def poll(self):
        try:
            line = self.inbox.get_nowait()
        except Empty:
            pass
        else:
            if line is None:
                self.root.destroy()
                return
            self.draw(line)
        self.root.after(16, self.poll)


def main():
    root = tk.Tk()
    root.withdraw()
    viewer = Viewer(root, sys.argv[1], "--check" in sys.argv)
    if not viewer.check:
        root.deiconify()
    Thread(target=read_frames, args=(viewer.inbox,), daemon=True).start()
    root.after(0, viewer.poll)
    print("C2 READY", flush=True)
    root.mainloop()
    return int(viewer.failed)


if __name__ == "__main__":
    sys.exit(main())
