# SPDX-License-Identifier: GPL-3.0-only
"""Local C2 desktop viewer. The OS on the FPGA owns navigation and drawing."""
from base64 import b64decode
from functools import lru_cache
from hashlib import sha256
from pathlib import Path
from queue import Empty, SimpleQueue
from threading import Thread
import re
import sys
import tkinter as tk
from tkinter import simpledialog

HEADER = b"P6\n720 480\n255\n"
BORDER = bytes(40 * 3)
WIDE_HEADER = b"P6\n960 540\n255\n"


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
    "F1": "F1", "F2": "F2", "F3": "F3",
}


def key_name(symbol):
    if len(symbol) == 1 and symbol.upper() in "WASDERQTGM123":
        return symbol.upper()
    return KEYS.get(symbol)


def wide_key(status, x, y):
    """Map the logical pixels drawn by kernel/ui/wide.c to shell shortcuts."""
    view = re.fullmatch(
        r"UI GUI (Home (Files|Notes|System|Shell)|Volumes /(?:ram|sd|dev)|"
        r"(?:Folder|Preview) [0-9]+/[0-9]+|Notes|System)(?: - [ -~]+)? \[HD\]", status)
    if not view:
        return None
    if 213 <= x <= 261 and 0 <= y <= 13:
        return "Tab"
    if not view[2] and 201 <= x <= 221 and 28 <= y <= 40:
        return "Escape"
    if 150 <= y <= 170:
        # Volumes, Folder and Preview all keep the Files button expanded.
        selected = view[2] or (view[1] if view[1] in ("Notes", "System") else "Files")
        left = 90
        for app, key in (("Files", "F1"), ("Notes", "F2"), ("System", "F3"), ("Shell", "Q")):
            right = left + (68 if selected == app else 24)
            if left <= x < right:
                return key
            left = right
    return None


def read_frames(inbox):
    for line in sys.stdin:
        inbox.put(line.rstrip("\r\n"))
    inbox.put(None)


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
        self.wide_status = ""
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
        self.panel = tk.Label(root, bd=0, highlightthickness=0, bg="black")
        self.panel.pack()
        self.panel.bind("<Button-1>", self.click)
        self.panel.bind("<Motion>", self.hover)
        bar = tk.Frame(root, bg=bg, padx=8, pady=8)
        bar.pack(fill="x")
        for name, key in (("1  TUI", "1"), ("2  GUI", "2"), ("M  Menu", "M"),
                          ("Back", "Escape"), ("Open", "Enter"), ("E  Note", "E"), ("Q  Shell", "Q")):
            tk.Button(bar, text=name, command=lambda k=key: self.send(k), takefocus=0,
                      bg="#292846", fg="#ffd3fb", activebackground="#ffd3fb",
                      activeforeground=bg, relief="flat", font=("Consolas", 10),
                      padx=8).pack(side="left", padx=3)
        tk.Label(bar, text="Arrows / WASD", bg=bg, fg="#b9ccef", font=("Consolas", 10)).pack(side="right")
        root.protocol("WM_DELETE_WINDOW", self.close)
        root.bind("<KeyPress>", self.key)
        root.report_callback_exception = self.error

    def error(self, *exc):
        sys.excepthook(*exc)
        self.failed = True
        self.root.destroy()

    def close(self):
        self.closing = True
        self.send("Q")

    def key(self, event):
        key = key_name(event.keysym)
        if key:
            self.send(key)
            return "break"

    def pointer_key(self, event):
        if self.busy or not self.wide_status:
            return None
        scale = self.picture.width() // 320
        return wide_key(self.wide_status, event.x // scale, event.y // scale)

    def hover(self, event):
        self.panel.configure(cursor="hand2" if self.pointer_key(event) else "")

    def click(self, event):
        key = self.pointer_key(event)
        if key:
            self.send(key)

    def send(self, key):
        # Do not queue stale actions while a frame is still arriving.
        if self.busy:
            return
        self.busy = True
        self.panel.configure(cursor="")
        if key == "E":
            value = simpledialog.askstring("Cyrene", "RAM note (1-55 printable ASCII characters)",
                                           parent=self.root)
            if not value or len(value) > 55 or not value.isascii() or not value.isprintable():
                self.busy = False
                self.status.config(text="Note unchanged   /   " + self.last)
                return
            key = "NOTE " + value
        self.status.config(text="Reading board...   /   " + self.last)
        print(key, flush=True)

    def draw(self, line):
        tag, encoded, status = line.split(" ", 2)
        ram = b64decode(encoded, validate=True)
        frame = self.scan.render(tag, ram)
        photo = tk.PhotoImage(master=self.root, data=frame, format="PPM")
        scale = self.wide_scale if tag == "W" else self.scale
        self.picture = photo if scale == 1 or self.check else photo.zoom(scale)
        self.panel.configure(image=self.picture, cursor="")
        self.wide_status = status if tag == "W" else ""
        plane = {"P": "160x120 RGB332", "T": "80x30 ANSI16", "W": "320x180 indexed"}[tag]
        self.last = f"{status[3:]}   /   {plane}   /   USB serial"
        self.status.configure(text=self.last)
        self.busy = False
        if self.check:
            pixels = self.root.tk.call(photo, "data", "-format", "PPM")
            if frame != pixels:
                raise ValueError("Tk pixel readback mismatch")
            print("C2", sha256(frame).hexdigest(), flush=True)
        elif self.closing:
            self.send("Q")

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
