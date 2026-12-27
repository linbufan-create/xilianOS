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
from mirror import Viewer, key_name, simpledialog, wide_key


def check_actions(viewer, desktop, legacy):
    for key in ("F1", "F2", "F3"):
        assert key_name(key) == key
    assert key_name("F4") is None
    for page, edges in (
        ("Home Files", (90, 158, 182, 206, 230)),
        ("Home Notes", (90, 114, 182, 206, 230)),
        ("Home System", (90, 114, 138, 206, 230)),
        ("Home Shell", (90, 114, 138, 162, 230)),
        ("Volumes /ram", (90, 158, 182, 206, 230)),
        ("Folder 0/0 - Empty folder", (90, 158, 182, 206, 230)),
        ("Preview 2/4", (90, 158, 182, 206, 230)),
        ("Notes - No note yet", (90, 114, 182, 206, 230)),
        ("System", (90, 114, 138, 206, 230)),
    ):
        status = f"UI GUI {page} [HD]"
        for i, action in enumerate(("F1", "F2", "F3", "Q")):
            assert wide_key(status, edges[i], 150) == action
            assert wide_key(status, edges[i+1]-1, 170) == action
        for x, y in ((89, 150), (230, 170), (97, 149), (97, 171), (212, 0), (262, 13),
                     (220, 14), (200, 37), (222, 37), (211, 27), (211, 41)):
            assert wide_key(status, x, y) is None
        assert wide_key(status, 213, 0) == wide_key(status, 261, 13) == "Tab"
        back = None if page.startswith("Home ") else "Escape"
        assert wide_key(status, 201, 28) == wide_key(status, 221, 40) == back
    for status in ("UI GUI Home Other [HD]", "UI TUI Home Files [HD]", "UI GUI Home Files"):
        assert wide_key(status, 105, 160) is None and wide_key(status, 214, 5) is None

    out = StringIO()
    with redirect_stdout(out):
        for scale in (1, 2):
            viewer.wide_scale = scale
            viewer.draw(desktop)
            event = SimpleNamespace(x=158*3*scale-1, y=171*3*scale-1)
            viewer.hover(event)
            assert viewer.panel.cget("cursor") == "hand2"
            viewer.click(event)
            assert viewer.busy and not viewer.panel.cget("cursor")
            viewer.click(event)
            viewer.key(SimpleNamespace(keysym="F3"))
            viewer.draw(desktop.replace("Home Files", "Notes"))
            viewer.click(SimpleNamespace(x=204*3*scale, y=33*3*scale))
            viewer.draw(legacy)
            viewer.click(event)
            assert not viewer.busy
        assert out.getvalue() == "F1\nEscape\n" * 2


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
    wide = bytearray(28800)
    wide[:8] = bytes.fromhex("0123456789abcdef")
    wide[160] = 0xa3
    wide[-1] = 0xf8
    image = scan.render("W", wide)
    header = b"P6\n960 540\n255\n"
    assert image.startswith(header) and len(image) == len(header) + 960 * 540 * 3
    lines = image[len(header):]
    stride = 960 * 3
    colors = bytes.fromhex("151328241f4038315c54467c7761a5a185c8d4b0e5f7c4df"
                           "ff86b7ffb580ffe4ac9be9d878b6e8b3c5efe6defafffaff")
    assert lines[:16*9] == b"".join(colors[i:i+3] * 3 for i in range(0, 48, 3))
    assert lines[:3*stride] == lines[:stride] * 3
    assert lines[3*stride:3*stride+18] == bytes.fromhex("ffe4ac" * 3 + "54467c" * 3)
    assert lines[-18:] == bytes.fromhex("fffaff" * 3 + "ff86b7" * 3)
    for plane, data in [("T", black), ("T", bytes(4800)), ("P", black[:-1]), ("X", black),
                        ("W", black), ("W", wide[:-1]), ("W", wide + b"\x00"), ("P", wide)]:
        try:
            scan.render(plane, data)
        except ValueError:
            continue
        raise AssertionError("Invalid RAM accepted")

    assert key_name("Up") == "UpArrow" and key_name("KP_2") == "2" and key_name("x") is None
    frame = "P " + b64encode(black).decode("ascii") + " UI GUI Home Files"
    desktop = "W " + b64encode(wide).decode("ascii") + " UI GUI Home Files [HD]"
    check_actions(viewer, desktop, frame)
    out = StringIO()
    with redirect_stdout(out):
        viewer.scale = 1
        viewer.draw(frame)
        assert viewer.picture.width() == 720
        viewer.key(SimpleNamespace(keysym="Tab"))
        viewer.key(SimpleNamespace(keysym="Return"))
        assert out.getvalue() == "Tab\n"  # No action before a fresh readback.
        viewer.wide_scale = 1
        viewer.draw(desktop)
        assert (viewer.picture.width(), viewer.picture.height()) == (960, 540)
        assert root.tk.call(viewer.picture, "data", "-format", "PPM") == image
        assert "320x180" in viewer.last
        viewer.wide_scale = 2
        viewer.draw(desktop)
        assert (viewer.picture.width(), viewer.picture.height()) == (1920, 1080)
        viewer.draw("T " + b64encode(text).decode("ascii") + " UI TUI Home Files")
        assert (viewer.picture.width(), viewer.picture.height()) == (720, 480)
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
    for view in ("menu", "tui", "wide" if "--wide" in sys.argv else "gui"):
        png = tk.PhotoImage(master=root, file=str(ROOT / "docs/display" / f"cyrene-{view}.png"))
        if view == "wide":
            assert (png.width(), png.height()) == (1920, 1080)
            png = png.subsample(2, 2)
        pixels = root.tk.call(png, "data", "-format", "PPM")
        print(sha256(pixels).hexdigest())


if __name__ == "__main__":
    if sys.argv[2:] not in ([], ["--wide"]):
        raise SystemExit("Usage: mirror_host.py hardware [--wide]")
    window = tk.Tk()
    window.withdraw()
    try:
        run(window, sys.argv[1])
    finally:
        window.destroy()
