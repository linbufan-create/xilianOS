# SPDX-License-Identifier: GPL-3.0-only
"""Exercise Tk without showing a window. Print independent PNG references."""
from base64 import b64encode
from contextlib import redirect_stdout
from hashlib import sha256
from io import StringIO
from pathlib import Path
import sys
from types import SimpleNamespace
import tkinter as tk

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from mirror import Viewer, key_name, simpledialog


def run(root, hardware):
    viewer = Viewer(root, hardware)
    scan = viewer.scan
    black = bytes(19200)
    assert scan.render("P", black).endswith(bytes(720 * 480 * 3))
    rgb = scan.render("P", bytes([0xe0, 0x1c, 3]) + black[3:])[15:]
    assert rgb[120:156] == bytes.fromhex("ff0000" * 4 + "00ff00" * 4 + "0000ff" * 4)
    # A has the top stroke 01110, bright white on ANSI red, doubled vertically.
    text = b"A\x1f" + b" \x07" * 2399
    cells = scan.render("T", text)[15:]
    assert cells[120:144] == bytes.fromhex("c03945" * 2 + "ffffff" * 3 + "c03945" * 3)
    assert cells[:2160] == cells[2160:4320]
    for plane, data in [("T", black), ("T", bytes(4800)), ("P", black[:-1]), ("X", black)]:
        try:
            scan.render(plane, data)
        except ValueError:
            continue
        raise AssertionError("Invalid RAM accepted")

    assert key_name("Up") == "UpArrow" and key_name("KP_2") == "2" and key_name("x") is None
    frame = "P " + b64encode(black).decode("ascii") + " UI GUI Home Files"
    out = StringIO()
    with redirect_stdout(out):
        viewer.scale = 1
        viewer.draw(frame)
        assert viewer.picture.width() == 720
        viewer.key(SimpleNamespace(keysym="Tab"))
        viewer.key(SimpleNamespace(keysym="Return"))
        assert out.getvalue() == "Tab\n"  # No action before a fresh readback.
        viewer.scale = 2
        viewer.draw(frame)
        assert viewer.picture.width() == 1440
        for invalid in (None, "", "a\nb", "a" * 56, "\u0100"):
            simpledialog.askstring = lambda *a, **kw: invalid
            viewer.send("E")
            assert not viewer.busy and out.getvalue() == "Tab\n"
        simpledialog.askstring = lambda *a, **kw: "Hello Cyrene"
        viewer.send("E")
        viewer.close()
        viewer.draw(frame)
        assert out.getvalue() == "Tab\nNOTE Hello Cyrene\nQ\n"
    for view in ("menu", "tui", "gui"):
        png = tk.PhotoImage(master=root, file=str(ROOT / "docs/display" / f"cyrene-{view}.png"))
        pixels = root.tk.call(png, "data", "-format", "PPM")
        print(sha256(pixels).hexdigest())


if __name__ == "__main__":
    window = tk.Tk()
    window.withdraw()
    try:
        run(window, sys.argv[1])
    finally:
        window.destroy()
