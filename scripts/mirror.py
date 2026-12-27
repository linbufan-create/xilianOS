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


def channel(n):
    return n << 5 | n << 2 | n >> 1


PIXELS = tuple(bytes((channel(c >> 5), channel(c >> 2 & 7), 85 * (c & 3))) * 4
               for c in range(256))


class Scanout:
    """Render the two static RAM planes with the C2 cursor hidden."""

    def __init__(self, hardware):
        rtl = Path(hardware) / "fpga/common"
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

    @lru_cache(maxsize=4096)
    def cell(self, ch, attr):
        fg, bg = self.palette[attr & 15], self.palette[attr >> 4]
        return tuple(bg + b"".join(fg if bit == "1" else bg for bit in row) + bg * 2
                     for row in self.rows[ch])

    def render(self, plane, ram):
        frame = bytearray(HEADER)
        if plane == "P" and len(ram) == 19200:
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
}


def key_name(symbol):
    if len(symbol) == 1 and symbol.upper() in "WASDERQTGM123":
        return symbol.upper()
    return KEYS.get(symbol)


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
        self.scale = 2 if root.winfo_screenwidth() >= 1600 and root.winfo_screenheight() >= 1180 else 1
        bg = "#10172b"
        root.title("XilianOS / Cyrene   -   USB serial")
        root.configure(bg=bg)
        root.resizable(False, False)
        self.status = tk.Label(root, text="Reading C2 video RAM...", anchor="w", bg=bg,
                               fg="#82e6ff", padx=12, pady=6, font=("Consolas", 11))
        self.status.pack(fill="x")
        self.panel = tk.Label(root, bd=0, highlightthickness=0, bg="black")
        self.panel.pack()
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

    def send(self, key):
        # Do not queue stale actions while a frame is still arriving.
        if self.busy:
            return
        self.busy = True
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
        self.picture = photo if self.scale == 1 or self.check else photo.zoom(self.scale)
        self.panel.configure(image=self.picture)
        plane = "160x120 RGB332" if tag == "P" else "80x30 ANSI16"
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
