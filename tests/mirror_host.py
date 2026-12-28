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
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from mirror import Viewer, key_name, simpledialog, wide_key


def check_actions(viewer, desktop, legacy):
    for key in ("F1", "F2", "F3", "F4", "F5", "F6", "F7", "F8", "F9", "F10", "F11", "F12"):
        assert key_name(key) == key
    assert key_name("F13") is None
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


def check_panel(viewer):
    ram = bytearray(28800)
    ram[146*160:147*160] = bytes.fromhex("33"*3 + "77"*10 + "33"*147)
    actions = ("F1", "F2", "F3", "Q")
    home = "UI GUI Home Notes [HD]"
    app = "UI GUI Folder 2/8 @108,33 [HD]"
    for i, key in enumerate(actions):
        top = 55+17*i
        assert wide_key(home, 12, top, ram) == wide_key(home, 145, top+15, ram) == key
        assert wide_key(home, 12, top+16, ram) is None
    for status in (home, app):
        for i, key in enumerate(actions):
            left = 32+58*i
            assert wide_key(status, left, 152, ram) == wide_key(status, left+55, 174, ram) == key
            assert wide_key(status, left+56, 160, ram) is None
        assert wide_key(status, 4, 152, ram) == ("M" if status == home else "Home")
        assert wide_key(status, 266, 152, ram) == wide_key(status, 303, 174, ram) == "F3"
        edge = "Home" if status == home else "SHOW"
        assert wide_key(status, 306, 152, ram) == wide_key(status, 317, 174, ram) == edge
        for x, y in ((3, 152), (28, 152), (105, 151), (105, 175), (265, 160), (304, 160), (318, 160)):
            assert wide_key(status, x, y, ram) is None
    assert wide_key(app, 12, 55, ram) is None
    assert wide_key(app, 145, 55, ram) == "ROW 1"
    assert wide_key(home, 11, 55, ram) is None and wide_key(home, 146, 55, ram) is None
    assert wide_key(home, 142, 0, ram) == wide_key(app, 177, 13, ram) == "F5"
    assert wide_key(home, 141, 0, ram) is None and wide_key(app, 178, 13, ram) is None

    # Exercise actual frame decoding and avoid multiple actions per readback.
    line = "W " + b64encode(ram).decode("ascii") + " "
    out = StringIO()
    with redirect_stdout(out):
        for scale in (1, 2):
            viewer.wide_scale = scale
            for status, x, y in ((home, 16, 160), (app, 16, 160), (home, 21, 72),
                                 (app, 32, 160), (app, 280, 160), (app, 310, 160)):
                viewer.draw(line + status)
                event = SimpleNamespace(x=x*3*scale, y=y*3*scale)
                viewer.click(event)
                viewer.click(event)
    assert out.getvalue() == "M\nHome\nF2\nF1\nF3\nSHOW\n" * 2
    for task in ("Files", "Notes", "System"):
        status = f"UI GUI Desktop {task} [HD]"
        assert wide_key(status, 310, 161, ram) == "SHOW"
        assert wide_key(status, 142, 0, ram) == wide_key(status, 201, 13, ram) == "F4"
        assert wide_key(status, 141, 0, ram) is None and wide_key(status, 202, 0, ram) is None
        assert wide_key(status, 16, 161, ram) == "Home"
        for i, key in enumerate(actions):
            assert wide_key(status, 50+58*i, 161, ram) == key
    for name in ("Shell", "Files @9,28", "Notes - No note yet", "System unknown"):
        assert wide_key(f"UI GUI Desktop {name} [HD]", 310, 161, ram) is None
    out = StringIO()
    with redirect_stdout(out):
        for scale in (1, 2):
            viewer.wide_scale = scale
            unit = scale*3
            viewer.draw(line + app)
            viewer.key(SimpleNamespace(keysym="F4"))
            viewer.draw(line + "UI GUI Desktop Files [HD]")
            for x, y in ((81, 31), (105, 41), (130, 55), (145, 55), (208, 32)):
                event = SimpleNamespace(x=x*unit, y=y*unit)
                viewer.click(event)
                assert not viewer.busy and not viewer.drag
            button = SimpleNamespace(x=311*unit, y=163*unit)
            viewer.click(button)
            viewer.click(button)
            assert viewer.busy
    assert out.getvalue() == "F4\nSHOW\n" * 2
    ram[147*160-1] = 0
    assert wide_key(home, 32, 160, ram) is None
    assert wide_key(home, 90, 160, ram) == "F1"
    assert wide_key(home, 160, 7, ram) is None


def panel(status, slot, hidden=False, tag="W", torn=False, reorder=False):
    # Sample the guest's taskbar at both zoom levels, including the short
    # underline on the hidden window. One logical pixel is one hex digit.
    ram = bytearray(28800)
    ram[146*160:147*160] = bytes.fromhex("33"*3 + "77"*10 + "33"*147)
    if reorder:
        ram[65*160+116:65*160+128] = bytes.fromhex("33"*6 + "11" + "33"*5)
    for row in (173, 174):
        bar = ["3"] * 320
        first = (53, 111, 169)[slot] if hidden else (38, 96, 154)[slot]
        for x in range(first, first + (14 if hidden else 44)):
            bar[x] = "b"
        if torn and row == 174:
            bar[first] = "3"
        ram[row*160:(row+1)*160] = bytes.fromhex("".join(bar))
    return f"{tag} " + b64encode(ram).decode("ascii") + f" UI GUI {status} [HD]"


def check_compact_panel(viewer):
    edge = bytes.fromhex("33"*3 + "77"*10 + "33"*147)
    ram = bytearray(28800)
    ram[170*160:171*160] = edge
    # Even a full old signature cannot activate a second set of targets.
    ram[146*160:147*160] = edge
    home = "UI GUI Home Files [HD]"
    folder = "UI GUI Folder 1/3 @left+Notes [HD]"
    for status in (home, folder):
        for y in (171, 179):
            for x in (2, 11):
                assert wide_key(status, x, y, ram) == ("M" if status == home else "Home")
            for x in (308, 317):
                assert wide_key(status, x, y, ram) == ("Home" if status == home else "SHOW")
            for start, action in zip((14, 26, 38, 50), ("F1", "F2", "F3", "Q")):
                for x in (start, start+9):
                    assert wide_key(status, x, y, ram) == action
            for x in (238, 280, 305):
                assert wide_key(status, x, y, ram) == "F3"
            for x in (1, 12, 13, 24, 25, 36, 37, 48, 49, 60, 237, 306, 307, 318):
                assert wide_key(status, x, y, ram) is None
        for x in (5, 18, 30, 41, 55, 165, 310):
            for y in (160, 170, 180):
                assert wide_key(status, x, y, ram) is None
    ram[171*160-1] ^= 1
    assert wide_key(home, 50, 160, ram) == "F1"
    assert wide_key(home, 18, 179, ram) is None
    ram[170*160:171*160] = edge
    ram[146*160:147*160] = bytes(160)
    ram[147*160+44:147*160+116] = b"\x11"*72

    def draw(page, slot, mark="bbbbbb", base="333333"):
        buf = ram.copy()
        at = 179*160 + (8, 14, 20)[slot]
        buf[at-160:at-157] = bytes.fromhex(base)
        buf[at:at+3] = bytes.fromhex(mark)
        viewer.draw("W " + b64encode(buf).decode("ascii") + f" UI GUI {page} [HD]")
        assert viewer.view.compact and viewer.view.panel and not viewer.view.dock

    def expect(key=None):
        assert out.getvalue() == (key+"\n" if key else ""), out.getvalue()
        assert viewer.busy == bool(key)
        out.seek(0)
        out.truncate()

    out = StringIO()
    with redirect_stdout(out), patch.object(viewer.root, "focus_displayof", return_value=viewer.root):
        for scale in (1, 2):
            viewer.wide_scale = scale
            for slot, task in enumerate(("Files", "Notes", "System")):
                page = "Folder 1/3 @left+Notes" if not slot else task
                point = SimpleNamespace(x=(18+12*slot)*3*scale, y=179*3*scale)
                for title, mark in ((page, "bbbbbb"), ("Desktop "+task, "33bb33")):
                    draw(title, slot, mark)
                    assert viewer.toggle_slot == slot
                    viewer.click(point)
                    viewer.click(point)
                    expect("F4")
                for mark, base in (("bbbbb3", "333333"), ("bbbbbb", "333332"), ("33bb33", "333333")):
                    draw(page, slot, mark, base)
                    assert viewer.toggle_slot is None
                    viewer.click(point)
                    expect(f"F{slot+1}")
            for page in ("Apps 1/2", "Confirm cat", "Clear Recent", "Output cat 1/1", "Switcher Notes"):
                draw(page, 0)
                viewer.click(SimpleNamespace(x=18*3*scale, y=175*3*scale))
                wheel_at(viewer, 18, 175, -120)
                expect()
            for symbol, state, result in (("Up", 8, "Backspace"), ("r", 4, "R"), ("d", 4, "F4"),
                                          ("Right", 8, "F2"), ("1", 4, "F4")):
                draw("Folder 1/3 @left+Notes", 0)
                event = SimpleNamespace(keysym=symbol, state=state)
                viewer.key(event)
                viewer.key_release(event)
                expect(result)
            draw("Folder 1/3", 0)
            for x, y in ((55, 175), (25, 175), (18, 170), (50, 160), (310, 176)):
                wheel_at(viewer, x, y, 120)
                expect()
            wheel_at(viewer, 23, 171, 120)
            expect("F3")
            draw("Desktop Files", 0, "33bb33")
            wheel_at(viewer, 38, 179, -120)
            expect("F2")


def check_task_clicks(viewer):
    def point(x, y=160):
        unit = viewer.picture.width() // 320
        return SimpleNamespace(x=x*unit, y=y*unit)

    def expect(key=None):
        assert out.getvalue() == (key+"\n" if key else ""), out.getvalue()
        assert viewer.busy == bool(key)
        out.seek(0)
        out.truncate()

    out = StringIO()
    with redirect_stdout(out):
        for scale in (1, 2):
            viewer.wide_scale = scale
            for page, task, slot in (("Volumes /ram", "Files", 0),
                                     ("Preview 2/4 @9,30", "Files", 0),
                                     ("Folder 3/9 @max", "Files", 0),
                                     ("Notes @right+Files", "Notes", 1),
                                     ("System @left", "System", 2)):
                frame = panel(page, slot)
                viewer.draw(frame)
                corner = point(32 + 58*slot, 152)
                viewer.click(corner)
                viewer.double_click(corner)
                expect("F4")
                viewer.draw(panel("Desktop " + task, slot, hidden=True))
                viewer.double_click(corner)
                expect()
                viewer.click(point(87 + 58*slot, 174))
                expect("F4")
                viewer.draw(frame)
                viewer.key(SimpleNamespace(keysym=f"F{slot+1}"))
                expect(f"F{slot+1}")

            # Clicking a different task must switch once, even if the
            # second press arrives after the selected button has changed.
            viewer.draw(panel("Notes @right+Files", 1))
            viewer.click(point(50))
            expect("F1")
            viewer.draw(panel("Folder 3/9 @left+Notes", 0))
            viewer.double_click(point(50))
            expect()
            for line, x, key in (
                    (panel("Desktop Files", 0, hidden=True), 108, "F2"),
                    (panel("Home Notes", 1), 108, "F2"),
                    (panel("Home Shell", 1), 220, "Q"),
                    (panel("System", 2), 280, "F3"),
                    (panel("Notes", 1, tag="W0"), 108, "F2"),
                    (panel("Notes", 1, torn=True), 108, "F2"),
                    (panel("Notes", 2), 108, "F2"),
                    (panel("Desktop Notes", 1), 108, "F2")):
                viewer.draw(line)
                viewer.click(point(x))
                expect(key)
            dock = bytearray(28800)
            dock[147*160+44:147*160+116] = b"\x11"*72
            viewer.draw("W " + b64encode(dock).decode("ascii") + " UI GUI System [HD]")
            viewer.click(point(160))
            expect("F3")
            for page in ("Apps 1/1", "Confirm id", "Output id 1/1", "Switcher Files"):
                viewer.draw(panel(page, 0))
                viewer.click(point(50))
                expect()
            viewer.draw(panel("Notes", 1))
            viewer.click(point(60, 30))
            assert viewer.drag
            viewer.click(point(108))
            viewer.cancel_drag()
            expect()
            viewer.inbox.put(panel("System", 2))
            viewer.click(point(108))
            expect()
            viewer.draw(viewer.inbox.get_nowait())


def check_task_keys(viewer, desktop, legacy):
    viewer.wide_scale = 1
    out = StringIO()

    def press(key, state=4, stamp=0):
        assert viewer.key(SimpleNamespace(keysym=key, state=state, time=stamp)) == "break"

    def release(key, stamp=0):
        viewer.key_release(SimpleNamespace(keysym=key, time=stamp))

    def expect(*keys):
        assert out.getvalue().splitlines() == list(keys), out.getvalue()
        out.seek(0)
        out.truncate()

    with redirect_stdout(out), patch.object(viewer.root, "focus_displayof",
                                            return_value=viewer.root) as focus:
        home = panel("Home Shell", 0)
        for slot, (page, task) in enumerate((("Folder 2/4 @max", "Files"),
                                             ("Notes @right+Files", "Notes"), ("System", "System"))):
            digit = str(slot+1)
            # Follow the same active, hidden and uncertain marks as a click.
            for line, key in ((home, "F"+digit),
                              (panel(page, slot), "F4"),
                              (panel("Desktop "+task, slot, hidden=True), "F4"),
                              (panel(page, slot, torn=True), "F"+digit),
                              (panel(page, slot, tag="W0"), "F"+digit)):
                viewer.draw(line)
                assert "Ctrl+1/2/3" in viewer.hint.cget("text")
                press(digit, 6)  # Caps Lock
                assert viewer.busy
                viewer.draw(home)
                press(digit)
                press(digit, 0)
                release(digit)
                expect(key)
            press("KP_"+digit)
            release("KP_"+digit)
            expect("F"+digit)
            viewer.draw(home)
            press(digit, 0)
            viewer.draw(home)
            press(digit)
            release(digit)
            expect(digit)  # A fresh plain press keeps its usual mode action.

        text = b64encode(b" \x07"*2400).decode("ascii")
        blocked = [desktop, legacy, "T " + text + " UI TUI Home Files"]
        blocked.extend(panel(page, 0) for page in
                       ("Apps 1/1", "Confirm id", "Output id 1/1", "Switcher Files", "Unknown"))
        for line in blocked:
            viewer.draw(line)
            assert "Ctrl+1/2/3" not in viewer.hint.cget("text")
            press("3")
            viewer.draw(home)
            press("3", 0)
            release("3")
            expect()

        # Reserve keys rejected while reading, dragging or losing focus.
        viewer.inbox.put(panel("System", 2))
        press("1")
        viewer.draw(viewer.inbox.get_nowait())
        viewer.click(SimpleNamespace(x=60*3, y=30*3))
        assert viewer.drag
        press("2")
        viewer.focus_out(None)
        focus.return_value = None
        press("3")
        focus.return_value = viewer.root
        for digit in "123":
            press(digit, 0)
            release(digit)
        expect()

        viewer.key(SimpleNamespace(keysym="Control_R"))
        press("1")
        press("2")  # Busy before this press.
        viewer.draw(home)
        release("Control_R")
        viewer.focus_out(None)
        press("1", 0)
        press("2", 0)
        release("1")
        release("2")
        expect("F1")
        press("numbersign", 5)
        press("3", 0)
        release("3", 150)
        press("3", 0, 150)  # X11 repeat after releasing the modifiers.
        release("3", 151)
        press("1", 5)
        press("1", 0)
        release("exclam")
        # A non-US layout can report a different keysym on release.
        press_key = SimpleNamespace(keysym="2", keycode=50, state=4)
        viewer.key(press_key)
        viewer.draw(home)
        viewer.key(SimpleNamespace(keysym="quotedbl", keycode=50, state=1))
        viewer.key(SimpleNamespace(keysym="2", keycode=50, state=0))
        viewer.key_release(SimpleNamespace(keysym="quotedbl", keycode=50))
        expect("F2")
        viewer.closing = True
        press("3")
        viewer.closing = False
        press("3", 0)
        release("3")
        expect()

        viewer.draw(panel("Notes", 1, tag="W0"))
        press("Tab")
        assert viewer.cycle
        press("2")
        press("Escape", 0)
        release("Control_L")
        press("2", 0)
        release("2")
        assert not viewer.cycle
        expect()


def wheel_at(viewer, x, y, delta=0, num=0, state=0):
    # MouseWheel can be delivered to another widget. Only the screen
    # coordinates locate the pointer relative to the board image.
    unit = viewer.picture.width() // 320
    viewer.wheel(SimpleNamespace(x_root=viewer.panel.winfo_rootx()+x*unit,
                                 y_root=viewer.panel.winfo_rooty()+y*unit,
                                 delta=delta, num=num, state=state))


def check_task_wheel(viewer, desktop, legacy):
    ram = bytearray(28800)
    ram[146*160:147*160] = bytes.fromhex("33"*3 + "77"*10 + "33"*147)
    panel = "W " + b64encode(ram).decode("ascii") + " UI GUI "
    old_panel = "W0 " + panel[2:]
    dock = bytearray(28800)
    dock[147*160+44:147*160+116] = b"\x11"*72
    old = "W " + b64encode(dock).decode("ascii") + " UI GUI "
    out = StringIO()

    def step(line, key, *event):
        viewer.draw(line + " [HD]")
        wheel_at(viewer, *event)
        wheel_at(viewer, *event)
        assert viewer.busy and out.getvalue() == key+"\n", out.getvalue()
        out.seek(0)
        out.truncate()

    with patch.object(viewer.root, "focus_displayof", return_value=viewer.root) as focus, \
            redirect_stdout(out):
        for scale in (1, 2):
            viewer.wide_scale = scale
            # Down moves forward, up moves backward, one step per readback.
            step(panel+"Home Files", "F2", 148, 152, -360)
            step(panel+"Notes @left+Files", "F3", 87, 174, 0, 5)
            step(panel+"System @max", "F1", 90, 152, -120)
            step(panel+"Preview 1/3 @108,33", "F3", 203, 174, 120)
            step(panel+"Desktop System", "F2", 145, 174, 0, 4)
            step(panel+"Home Notes", "F1", 32, 152, 120)
            step(panel+"Home Shell", "F1", 44, 155, -120)
            step(panel+"Home Shell", "F3", 44, 155, 120)
            step(old_panel+"Home Files", "F3", 32, 160, 120)
            step(old_panel+"System", "F1", 148, 160, -120)
            step(old+"Home Files", "F3", 90, 150, 120)
            step(old+"System", "F1", 205, 170, -120)
            for line in (desktop, legacy, panel+"Switcher System [HD]", panel+"Apps 1/2 [HD]",
                         panel+"Confirm motd [HD]", panel+"Output motd 1/3 [HD]"):
                viewer.draw(line)
                wheel_at(viewer, 120, 160, 120)
                assert not viewer.busy
            viewer.draw(old+"Home Shell [HD]")
            wheel_at(viewer, 162, 160, 120)  # Shell starts earlier on this dock.
            wheel_at(viewer, 89, 160, 120)
            viewer.draw(panel+"Home Files [HD]")
            for x, y in ((32, 151), (32, 175), (31, 160), (88, 160), (147, 160), (204, 160),
                         (206, 160), (16, 160), (280, 160), (310, 160), (56, 62)):
                wheel_at(viewer, x, y, -120)
            wheel_at(viewer, 50, 160)
            wheel_at(viewer, 50, 160, 120, state=4)
            focus.return_value = None
            wheel_at(viewer, 50, 160, 120)
            focus.return_value = viewer.root
            viewer.inbox.put(panel+"Notes [HD]")
            wheel_at(viewer, 50, 160, 120)
            viewer.draw(viewer.inbox.get_nowait())
            viewer.click(SimpleNamespace(x=60*scale*3, y=32*scale*3))
            assert viewer.drag
            wheel_at(viewer, 50, 160, 120)
            viewer.cancel_drag()
            viewer.draw(old_panel+"Notes [HD]")
            viewer.key(SimpleNamespace(keysym="Control_L"))
            viewer.key(SimpleNamespace(keysym="Tab", state=4))
            assert viewer.cycle and not viewer.busy
            wheel_at(viewer, 50, 160, 120)
            viewer.key(SimpleNamespace(keysym="Escape"))
            viewer.key_release(SimpleNamespace(keysym="Control_L"))
            viewer.root.update_idletasks()
            assert not viewer.cycle and not viewer.busy and not out.getvalue()


def check_switcher(viewer, desktop):
    for task in ("Files", "Notes", "System"):
        status = f"UI GUI Switcher {task} [HD]"
        for i, key in enumerate(("F1", "F2", "F3")):
            left = 53+73*i
            assert wide_key(status, left, 57) == wide_key(status, left+67, 106) == key
            for x, y in ((left-1, 57), (left, 56), (left+68, 106), (left+67, 107)):
                assert wide_key(status, x, y) is None
        for x, y, key in ((55, 113, "F5"), (211, 118, "Enter"), (271, 45, "Escape"),
                          (113, 113, "LeftArrow"), (125, 113, "RightArrow")):
            assert wide_key(status, x, y) == key
        for x, y in ((47, 60), (207, 31), (310, 166), (200, 160), (8, 158)):
            assert wide_key(status, x, y) is None
    for bad in ("Shell", "Files @9,28", "Notes - No note yet", "System unknown"):
        assert wide_key(f"UI GUI Switcher {bad} [HD]", 56, 70) is None
    line = desktop.replace("Home Files", "Switcher Notes")
    out = StringIO()
    with redirect_stdout(out):
        for scale in (1, 2):
            viewer.wide_scale = scale
            unit = scale*3

            def point(x, y):
                return SimpleNamespace(x=x*unit, y=y*unit, delta=-120, num=0,
                                       x_root=viewer.panel.winfo_rootx()+x*unit,
                                       y_root=viewer.panel.winfo_rooty()+y*unit)

            viewer.draw(desktop)
            viewer.key(SimpleNamespace(keysym="F5"))
            viewer.draw(line)
            viewer.click(point(60, 32))
            viewer.wheel(point(40, 60))
            assert not viewer.drag and not viewer.busy
            viewer.wheel(point(65, 61))
            viewer.wheel(point(65, 61))
            viewer.draw(line)
            viewer.click(point(250, 95))
            viewer.key(SimpleNamespace(keysym="Escape"))
            viewer.draw(line)
            viewer.click(point(250, 45))
    assert out.getvalue() == "F5\nDownArrow\nF3\nEscape\n" * 2


def check_task_cycle(viewer, desktop, legacy):
    ram = bytearray(28800)
    ram[146*160:147*160] = bytes.fromhex("33"*3 + "77"*10 + "33"*147)
    prefix = "W " + b64encode(ram).decode("ascii") + " UI GUI "
    viewer.wide_scale = 1
    out = StringIO()

    def draw(page):
        viewer.draw(prefix + page + " [HD]")

    def key(name="Tab", state=4):
        return viewer.key(SimpleNamespace(keysym=name, state=state))

    def release(side="Control_L"):
        viewer.key_release(SimpleNamespace(keysym=side))

    def expect(*actions):
        viewer.root.update_idletasks()
        assert out.getvalue().splitlines() == list(actions), out.getvalue()
        out.seek(0)
        out.truncate()

    # The test window is intentionally withdrawn.
    with redirect_stdout(out), patch.object(viewer.root, "focus_displayof", return_value=viewer.root) as focus:
        # A quick tap can end before the first serial response.
        draw("Preview 2/3 @left+Notes")
        assert "Ctrl+Tab" in viewer.hint.cget("text")
        key("Control_L")
        assert key() == "break"
        release()
        expect("F5")
        draw("Switcher Notes")
        expect("TASK Notes SELECT")
        assert viewer.busy and not viewer.cycle

        # Previous task sits left of Notes. Reverse must reach System.
        draw("Notes @right+Files")
        key("Control_R")
        key("Control_L")
        key("ISO_Left_Tab")
        draw("Switcher Files")
        expect("F5", "TASK Files PREV")
        draw("Switcher System")
        release("Control_R")
        key("Return", 0)
        key("F10", 0)
        viewer.send("Enter")
        viewer.click(SimpleNamespace(x=60*3, y=64*3))
        expect()
        release()
        expect("TASK System SELECT")

        # Bursts are reduced modulo the three tasks, even over two slow frames.
        draw("Desktop Files")
        key()
        for _ in range(302):
            key()
        key(state=5)
        expect("F5")
        draw("Switcher Notes")
        expect("TASK Notes NEXT")
        key(state=5)
        release()
        draw("Switcher System")
        expect("TASK System PREV")
        draw("Switcher Notes")
        expect("TASK Notes SELECT")

        # A manually opened switcher advances directly. Cancel a pending
        # move, and test loss of focus both before and after releasing Ctrl.
        draw("Switcher Files")
        key("Control_L")
        key()
        key("Escape", 0)
        draw("Switcher Notes")
        expect("TASK Files NEXT", "TASK Notes CANCEL")
        draw("Home Files")
        key()  # A held Tab after Esc must not start another gesture.
        release()
        expect()
        draw("Home Notes")
        key("Control_L")
        key()
        viewer.focus_out(None)
        draw("Switcher Notes")
        expect("F5", "TASK Notes CANCEL")
        cancel = SimpleNamespace(x=271*3, y=45*3)
        for veto in (lambda: viewer.focus_out(None), lambda: key("Escape", 0),
                     lambda: viewer.click(cancel)):
            draw("Home Shell")
            key("Control_L")
            key(state=5)
            draw("Switcher Files")
            draw("Switcher System")
            release()
            veto()
            expect("F5", "TASK Files PREV", "TASK System CANCEL")
        draw("Home Notes")
        key()
        draw("Switcher Notes")
        focus.return_value = None
        release()
        expect("F5", "TASK Notes CANCEL")
        focus.return_value = viewer.root

        # A real - but early - fixed panel can reject F5. Until that
        # explicit response, do not infer support from a stale status.
        old_panel = "W0 " + prefix[2:]
        draw("Home Files")
        key(state=5)
        release()
        expect("F5")
        viewer.draw(old_panel + "Home Files [HD]")
        expect("F3")
        viewer.draw(old_panel + "System [HD]")
        key()
        release()
        expect("F1")
        draw("System")
        key()
        key()
        release()
        viewer.draw(old_panel + "System [HD]")
        expect("F5", "F2")
        draw("Home Files")
        key()
        release()
        viewer.draw(old_panel + "Notes [HD]")
        expect("F5")
        assert not viewer.cycle
        draw("Notes")
        key()
        key("Escape", 0)
        release()
        viewer.draw(old_panel + "Notes [HD]")
        expect("F5")
        assert not viewer.cycle

        # Original HD dock. Preview in the viewer, never send F5 or a
        # generic Enter. Unknown wide buffers stay ineligible below.
        dock = bytearray(28800)
        dock[147*160+44:147*160+116] = b"\x11"*72
        old = "W " + b64encode(dock).decode("ascii") + " UI GUI "
        viewer.draw(old + "Home Files [HD]")
        key("Control_L")
        key(state=5)
        assert viewer.cycle.expected == "System"
        assert len(viewer.panel.find_withtag("dock-tasks")) == 6
        key("F10", 0)
        expect()
        release()
        expect("F3")
        assert not viewer.panel.find_withtag("dock-tasks")
        viewer.draw(old + "System [HD]")
        key()
        key()
        release()
        expect("F2")
        viewer.draw(old + "Preview 1/3 [HD]")
        key()
        key()
        key()
        release()
        expect()  # Never reopen Files on top of its own preview.
        for veto in (lambda: key("Escape", 0), lambda: viewer.focus_out(None),
                     lambda: viewer.click(cancel), lambda: viewer.draw(old + "Home Files [HD]")):
            key("Control_L")
            key()
            release()
            veto()
            expect()
            assert not viewer.cycle and not viewer.panel.find_withtag("dock-tasks")
        focus.return_value = None
        key()
        release()
        expect()
        focus.return_value = viewer.root
        # A double click that dismisses the strip must not also click Shell.
        shell = SimpleNamespace(x=213*3, y=160*3)
        viewer.draw(old + "Home Files [HD]")
        key("Control_L")
        key()
        viewer.click(shell)
        release()
        viewer.double_click(shell)
        expect()
        assert not viewer.busy and not viewer.cycle
        viewer.click(shell)
        expect("Q")
        dock[147*160+80] = 0
        viewer.draw("W " + b64encode(dock).decode("ascii") + " UI GUI Notes [HD]")
        assert not viewer.view.can_cycle

        # A different card or an unsupported kernel must never cause a commit.
        draw("Switcher System")
        key()
        release()
        draw("Switcher Notes")
        expect("TASK System NEXT", "TASK Notes CANCEL")
        draw("Notes")
        key()
        release()
        draw("Notes")
        assert not viewer.cycle
        expect("F5")
        key("F5", 0)
        key()  # Ignore a new chord during an unrelated request.
        release()
        draw("Switcher Files")
        key("Return", 0)
        expect("F5", "Enter")
        for frame in (desktop, legacy, prefix + "Apps 2/3 [HD]",
                      prefix + "Confirm test-app [HD]", prefix + "Output test-app 1/2 [HD]"):
            viewer.draw(frame)
            assert "Ctrl+Tab" not in viewer.hint.cget("text")
            key()
            release()
            assert not viewer.cycle and not viewer.busy
        expect()


def check_windows(viewer, desktop, legacy):
    # Rows have a one-pixel gap. A partial last page has no targets below its last row.
    for page, rows in (("Volumes /ram", 3), ("Folder 0/0 - Empty folder", 0),
                       ("Folder 2/8", 6), ("Folder 8/8", 2),
                       ("Folder 64/64 - First 64 entries", 4), ("Preview 1/1", 0)):
        for x, y in ((21, 24), (0, 14), (108, 33)):
            suffix = "" if (x, y) == (21, 24) else f" @{x},{y}"
            status = f"UI GUI {page}{suffix} [HD]"
            assert wide_key(status, x+180, y+4) == wide_key(status, x+200, y+16) == "Escape"
            assert wide_key(status, 220, 13) == "Tab"
            for i in range(6):
                top = y + 21 + i*12
                key = f"ROW {i+1}" if i < rows else None
                assert wide_key(status, x+7, top) == wide_key(status, x+202, top+10) == key
                for dx, dy in ((6, 0), (203, 10), (7, 11)):
                    assert wide_key(status, x+dx, top+dy) is None
    for page in ("Folder 1/0", "Folder 0/1", "Folder 64/65", "Home Shell @0,14",
                 "System @01,33", "Notes @109,33", "System @0,13", "Notes @0,34",
                 "Notes - No note yet @21,24 @50,14"):
        assert wide_key(f"UI GUI {page} [HD]", 220, 5) is None

    for factor in (1, 2):
        viewer.wide_scale = factor
        s = 3*factor

        def point(x, y, delta=0, num=0):
            return SimpleNamespace(x=x*s, y=y*s, x_root=viewer.panel.winfo_rootx()+x*s,
                                   y_root=viewer.panel.winfo_rooty()+y*s, delta=delta, num=num)

        out = StringIO()
        with redirect_stdout(out):
            folder = desktop.replace("Home Files", "Folder 2/8")
            viewer.draw(folder)
            title = point(66, 38)
            viewer.hover(title)
            assert viewer.panel.cget("cursor") == "fleur"
            viewer.click(title)
            viewer.hover(point(128, 30))
            assert viewer.panel.coords("outline") == [83*s, 16*s, 292*s-1, 126*s-1]
            viewer.wheel(point(55, 55, 120))
            viewer.key(SimpleNamespace(keysym="Return"))
            viewer.click(point(55, 55))
            assert not out.getvalue()
            viewer.release(point(128, 30))
            assert not viewer.panel.find_withtag("outline") and viewer.busy
            viewer.release(title)
            viewer.click(title)
            viewer.wheel(point(55, 55, 120))
            assert out.getvalue() == "MOVE 83 16\n"
            viewer.draw(folder.replace(" [HD]", " @83,16 [HD]"))
            viewer.click(point(100, 26))
            viewer.release(point(999, 999))
            viewer.draw(folder.replace(" [HD]", " @108,33 [HD]"))
            viewer.click(point(120, 38))
            viewer.release(point(-10, -10))
            assert out.getvalue().endswith("MOVE 108 33\nMOVE 0 14\n")

            out.seek(0)
            out.truncate()
            viewer.draw(folder)
            viewer.click(title)
            viewer.release(title)
            viewer.click(title)
            viewer.key(SimpleNamespace(keysym="Escape"))
            viewer.key_release(SimpleNamespace(keysym="Escape"))
            viewer.release(point(72, 43))
            viewer.click(title)
            viewer.draw(legacy)
            viewer.release(point(77, 30))
            viewer.click(point(55, 55))
            viewer.wheel(point(55, 55, 120))
            assert not out.getvalue() and not viewer.panel.find_withtag("outline")
            viewer.draw(folder.replace(" [HD]", " @108,33 [HD]"))
            viewer.click(point(31, 50))
            viewer.wheel(point(31, 50, 120))
            viewer.click(point(170, 114))
            viewer.draw(folder)
            viewer.wheel(point(55, 55, 120))
            viewer.draw(desktop.replace("Home Files", "Preview 1/3"))
            viewer.wheel(point(55, 55, -120))
            viewer.draw(desktop.replace("Home Files", "Volumes /dev"))
            viewer.wheel(point(55, 55, num=4))
            viewer.draw(desktop.replace("Home Files", "Notes"))
            viewer.wheel(point(55, 55, num=5))
            assert out.getvalue() == "ROW 6\nUpArrow\nDownArrow\nUpArrow\n"


def check_maximized(viewer, desktop):
    status = "UI GUI Folder 3/9 @max [HD]"
    for i in range(8):
        top = 33 + i*12
        assert wide_key(status, 7, top) == wide_key(status, 312, top+10) == f"ROW {i+1}"
        for x, y in ((6, top), (313, top), (7, top+11)):
            assert wide_key(status, x, y) is None
        assert wide_key(status.replace("3/9", "9/9"), 8, top) == ("ROW 1" if i == 0 else None)
    assert wide_key(status, 220, 14) == wide_key(status, 288, 29) == "F6"
    assert wide_key(status, 289, 14) == wide_key(status, 319, 29) == "Escape"
    assert wide_key(status, 201, 28) is None
    for page in ("Home Shell @max", "Switcher Notes @max", "System @max @1,16", "Notes @max @max"):
        assert wide_key(f"UI GUI {page} [HD]", 220, 18) is None

    for factor in (1, 2):
        viewer.wide_scale = factor
        s = 3*factor

        def point(x, y):
            return SimpleNamespace(x=x*s, y=y*s, x_root=viewer.panel.winfo_rootx()+x*s,
                                   y_root=viewer.panel.winfo_rooty()+y*s, delta=120, num=0)

        folder = desktop.replace("Home Files", "Folder 3/9 @max")
        out = StringIO()
        with redirect_stdout(out):
            viewer.draw(folder.replace(" @max", ""))
            title = point(50, 32)
            viewer.click(title)
            viewer.release(title)
            viewer.double_click(title)
            viewer.double_click(title)
            assert viewer.busy and out.getvalue() == "F6\n"
            viewer.draw(folder)
            title = point(100, 18)
            viewer.click(title)
            assert not viewer.busy and not viewer.drag
            viewer.double_click(title)
            viewer.draw(folder)
            viewer.click(point(240, 22))
            viewer.draw(folder)
            viewer.wheel(point(312, 129))
            viewer.wheel(point(313, 80))
            viewer.click(point(312, 127))
            viewer.draw(folder.replace("Folder 3/9", "Preview 2/5"))
            viewer.wheel(point(312, 128))
            viewer.draw(folder)
            viewer.key(SimpleNamespace(keysym="F6"))
        assert out.getvalue() == "F6\nF6\nF6\nROW 8\nUpArrow\nF6\n"


def check_snap(viewer):
    for x, side, shortcut in ((0, "left", "F7"), (160, "right", "F8")):
        status = f"UI GUI Folder 3/9 @{side}+Notes [HD]"
        for i in range(8):
            y = 33 + 12*i
            assert wide_key(status, x+7, y) == wide_key(status, x+152, y+10) == f"ROW {i+1}"
            assert wide_key(status, x+153, y) is None and wide_key(status, x+7, y+11) is None
            assert wide_key(status.replace("3/9", "9/9"), x+7, y) == ("ROW 1" if not i else None)
        assert wide_key(status, x+103, 14) == wide_key(status, x+129, 29) == shortcut
        assert wide_key(status, x+130, 14) == wide_key(status, x+159, 29) == "Escape"
        peer = 160-x
        assert wide_key(status, peer, 14) == wide_key(status, peer+159, 145) == "F2"
        assert wide_key(status.replace("+Notes", ""), peer+32, 80) is None
        assert wide_key(status.replace("+Notes", "+System"), peer+88, 66) == "F3"
        assert wide_key(status, 311, 157) == "SHOW"
    for page in ("Home Files @right", "Switcher Notes @left", "Notes @left+Notes",
                 "Folder 3/9 @right+Files", "System @max+Files", "Notes @right+Shell"):
        assert wide_key(f"UI GUI {page} [HD]", 220, 5) is None

    ram = bytearray(28800)
    ram[146*160:147*160] = bytes.fromhex("33"*3 + "77"*10 + "33"*147)
    line = "W " + b64encode(ram).decode("ascii") + " UI GUI "
    both = line + "Folder 3/9 @right+Notes [HD]"
    for scale in (1, 2):
        viewer.wide_scale = scale
        unit = 3*scale

        def point(x, y):
            return SimpleNamespace(x=x*unit, y=y*unit, x_root=viewer.panel.winfo_rootx()+x*unit,
                                   y_root=viewer.panel.winfo_rooty()+y*unit, num=0, delta=120)

        out = StringIO()
        with redirect_stdout(out):
            for edge, x in ((5, 0), (314, 160)):
                viewer.draw(line + "Folder 3/9 [HD]")
                viewer.click(point(85, 30))
                viewer.hover(point(edge, 90))
                assert viewer.panel.coords("outline") == [x*unit, 14*unit, (x+160)*unit-1, 146*unit-1]
                viewer.release(point(edge, 90))
                assert viewer.busy and not viewer.drag
            viewer.draw(line + "Folder 3/9 @0,14 [HD]")
            viewer.click(point(3, 25))
            viewer.release(point(3, 25))
            assert not viewer.busy and not viewer.drag
            viewer.draw(both)
            viewer.wheel(point(120, 40))
            viewer.click(point(175, 21))
            assert not viewer.busy and not viewer.drag
            viewer.double_click(point(175, 21))
            viewer.draw(both)
            viewer.wheel(point(312, 128))
            viewer.draw(both)
            viewer.click(point(175, 120))
            viewer.draw(both)
            viewer.click(point(100, 110))
            viewer.draw(line + "Notes @left+Files [HD]")
            viewer.click(point(166, 95))
            viewer.draw(both)
            viewer.click(point(274, 20))
        assert out.getvalue() == "F7\nF8\nF6\nUpArrow\nROW 8\nF2\nF1\nF8\n"


def check_edge_drag(viewer):
    ram = bytearray(28800)
    ram[146*160:147*160] = bytes.fromhex("33"*3 + "77"*10 + "33"*147)
    frame = "W " + b64encode(ram).decode("ascii") + " UI GUI Folder 3/9 [HD]"
    dock = bytearray(28800)
    dock[147*160+44:147*160+116] = b"\x11"*72
    old = "W " + b64encode(dock).decode("ascii") + " UI GUI Notes [HD]"
    for scale in (1, 2):
        viewer.wide_scale = scale
        unit = 3*scale

        def point(x, y):
            return SimpleNamespace(x=x*unit, y=y*unit)

        def clean():
            assert not viewer.drag and not viewer.panel.find_withtag("outline")
            assert not viewer.panel.find_withtag("drop-label")

        title = point(85, 30)
        out = StringIO()
        with redirect_stdout(out):
            viewer.draw(frame)
            viewer.click(title)
            colors = set()
            for x, y, left, right, caption in (
                    (5, 14, 0, 160, "Snap left   F7"),
                    (314, 145, 160, 320, "Snap right   F8"),
                    (319, 5, 0, 320, "Maximize   F6")):
                viewer.hover(point(x, y))
                assert viewer.panel.coords("outline") == [left*unit, 14*unit, right*unit-1, 146*unit-1]
                assert viewer.panel.itemcget("drop-caption", "text") == caption
                x0, y0, x1, y1 = viewer.panel.bbox("drop-caption")
                assert left*unit < x0 < x1 < right*unit and 14*unit < y0 < y1 < 146*unit
                color = viewer.panel.itemcget("outline", "fill")
                assert color and viewer.panel.itemcget("outline", "stipple")
                colors.add(color)
                labels = viewer.panel.find_withtag("drop-label")
                viewer.hover(point(x, y))
                assert len(labels) == 2 and viewer.panel.find_withtag("drop-label") == labels
            assert len(colors) == 3
            for x, y in ((6, 14), (313, 145), (0, 146), (0, 13), (140, 6),
                         (-1, 0), (320, 0), (140, -1)):
                viewer.hover(point(x, y))
                assert not viewer.panel.find_withtag("drop-label")
                assert not viewer.panel.itemcget("outline", "fill")
            viewer.hover(point(0, 0))
            assert not out.getvalue()
            viewer.release(point(85, 0))
            viewer.release(point(85, 0))
            clean()
            assert viewer.busy and out.getvalue() == "F6\n"
            viewer.draw(frame.replace(" [HD]", " @max [HD]"))
            viewer.double_click(point(20, 2))  # No launcher under the target.
            assert not viewer.busy

            # A target is provisional. Release in the workspace to move.
            viewer.draw(frame)
            viewer.click(title)
            viewer.hover(point(150, 5))
            viewer.release(point(100, 33))
            clean()
            assert out.getvalue() == "F6\nMOVE 36 27\n"
            out.seek(0)
            out.truncate()
            def hold_escape():
                esc = SimpleNamespace(keysym="Escape")
                viewer.key(esc)
                viewer.key(esc)
                viewer.key_release(esc)

            for cancel in (hold_escape, lambda: viewer.focus_out(None), lambda: viewer.draw(frame)):
                viewer.draw(frame)
                viewer.click(title)
                viewer.hover(point(150, 0))
                cancel()
                viewer.release(point(150, 0))
                viewer.double_click(title)
                clean()
                assert not out.getvalue() and not viewer.busy
            viewer.key(SimpleNamespace(keysym="Escape"))
            assert out.getvalue() == "Escape\n"
            out.seek(0)
            out.truncate()
            viewer.draw(frame)
            # Cancellation consumes only the trailing press. A fresh double
            # click must still maximize.
            viewer.click(title)
            viewer.release(title)
            viewer.double_click(title)
            assert out.getvalue() == "F6\n"
            out.seek(0)
            out.truncate()

            # The original expanding dock and known pre-switcher fixed
            # firmware retain ordinary motion at the top and sides.
            for legacy in (old, "W0 " + frame[2:]):
                for edge in (point(85, 0), point(0, 90), point(319, 90)):
                    viewer.draw(legacy)
                    viewer.click(title)
                    viewer.hover(edge)
                    assert not viewer.panel.find_withtag("drop-label")
                    viewer.release(edge)
                    clean()
            assert out.getvalue() == "MOVE 21 14\nMOVE 0 33\nMOVE 108 33\n" * 2


def check_alt_drag(viewer):
    frame = panel("Folder 3/9 @31,23", 0)
    legacy = bytearray(28800)
    legacy[147*160+44:147*160+116] = b"\x11"*72
    dock = "W " + b64encode(legacy).decode("ascii") + " UI GUI System [HD]"
    out = StringIO()

    def expect(command=""):
        assert out.getvalue() == command and viewer.busy == bool(command), out.getvalue()
        assert not viewer.drag and not viewer.panel.find_withtag("outline")
        assert not viewer.panel.find_withtag("drop-label")
        out.seek(0)
        out.truncate()

    with redirect_stdout(out), patch.object(viewer.root, "focus_displayof",
                                            return_value=viewer.root) as focus:
        for scale in (1, 2):
            viewer.wide_scale = scale
            unit = 3*scale

            def point(x, y, state=0):
                return SimpleNamespace(x=x*unit, y=y*unit, state=state)

            for state in (0x08, 0x20000):
                # Begin on an actual directory row, not the title. Releasing
                # Alt first must never turn the mouse release into Open.
                row = point(91, 49, state)
                viewer.draw(frame)
                assert viewer.view.key(91, 49) == "ROW 1"
                assert "Alt+Drag" in viewer.last
                viewer.hover(row)
                assert viewer.panel.cget("cursor") == "fleur"
                viewer.click(row)
                assert viewer.drag == (60, 26)
                viewer.hover(point(0, 90))
                assert viewer.drop_key == "F7"
                viewer.hover(point(103, 55))
                assert not out.getvalue() and not viewer.drop_key
                viewer.release(point(103, 55))
                expect("MOVE 43 29\n")
                viewer.draw(frame)
                viewer.click(row)
                viewer.release(point(91, 49))
                viewer.double_click(point(91, 49))
                expect()
                viewer.click(point(91, 49))
                expect("ROW 1\n")

            for page, x, y, key in (("Notes", 0, 80, "F7"), ("System", 319, 90, "F8"),
                                   ("Preview 1/3", 150, 3, "F6")):
                viewer.draw(panel(page, 0))
                viewer.click(point(100, 90, 8))
                edge = point(x, y)
                viewer.hover(edge)
                assert viewer.drop_key == key and viewer.panel.find_withtag("drop-caption")
                assert not out.getvalue()
                viewer.release(edge)
                viewer.release(edge)
                expect(key + "\n")

        viewer.draw(frame)
        # Match the rounded body exactly, without the corners or shadow.
        for x, y in ((34, 23), (31, 26), (32, 24), (238, 131), (239, 129), (236, 132)):
            viewer.click(point(x, y, 8))
            assert viewer.drag == (x-31, y-23)
            viewer.release(point(x, y))
            expect()
        for x, y in ((31, 23), (33, 23), (239, 130), (239, 132), (31, 133),
                     (240, 90), (30, 49), (45, 160), (10, 3)):
            viewer.click(point(x, y, 8))
            assert not viewer.drag
            viewer.release(point(319, 90))
            expect()

        # Block mixed modifiers, focus loss, pending frames and repeats
        # following cancellation. A later ordinary title drag still works.
        for state in (8 | 4, 8 | 1, 0x20000 | 4):
            viewer.click(point(91, 49, state))
            expect()
        focus.return_value = None
        viewer.click(row)
        expect()
        focus.return_value = viewer.root
        for cancel in (lambda: viewer.focus_out(None), lambda: viewer.draw(frame),
                       lambda: viewer.inbox.put(frame)):
            viewer.click(row)
            assert viewer.drag
            viewer.hover(point(0, 90))
            cancel()
            viewer.release(point(0, 90))
            viewer.double_click(point(91, 49))
            expect()
        viewer.draw(viewer.inbox.get_nowait())
        viewer.click(row)
        esc = SimpleNamespace(keysym="Escape")
        viewer.key(esc)
        viewer.key_release(esc)
        viewer.release(point(319, 90))
        expect()
        viewer.click(point(90, 30))
        viewer.release(point(100, 30))
        expect("MOVE 41 23\n")

        for line, x, y in ((dock, 91, 49), ("W0 " + frame[2:], 91, 49),
                           (panel("Home Files", 0), 45, 58),
                           (panel("Folder 3/9 @max", 0), 70, 34),
                           (panel("Folder 3/9 @left+Notes", 0), 250, 55),
                           (panel("Desktop Files", 0), 49, 160),
                           (panel("Apps 1/2", 0), 44, 62),
                           (panel("Switcher Files", 0), 55, 66),
                           (panel("Confirm id", 0), 220, 105),
                           (panel("Output id 1/1", 0), 220, 122)):
            viewer.draw(line)
            assert "Alt+Drag" not in viewer.last
            viewer.click(point(x, y, 8))
            assert not viewer.drag
            viewer.release(point(0, 90))
            viewer.double_click(point(x, y))
            expect()


def check_window_menu(viewer):
    out = StringIO()
    assert viewer.panel.bind("<Button-3>")

    def point(x, y, state=0):
        unit = viewer.picture.width() // 320
        return SimpleNamespace(x=x*unit, y=y*unit, state=state)

    def expect(command=""):
        assert not viewer.window_menu and not viewer.panel.find_withtag("window-menu")
        assert out.getvalue() == command and viewer.busy == bool(command), out.getvalue()
        out.seek(0)
        out.truncate()

    def press(symbol, state=0):
        event = SimpleNamespace(keysym=symbol, state=state)
        viewer.key(event)
        viewer.key_release(event)

    frame = panel("Folder 3/9", 0)
    with redirect_stdout(out), patch.object(viewer.root, "focus_displayof",
                                            return_value=viewer.root) as focus:
        for scale in (1, 2):
            viewer.wide_scale = scale
            for status, index, label, key in (
                    ("Folder 3/9 @108,33", 0, "Maximize", "F6"),
                    ("Preview 1/2 @max", 0, "Restore", "F6"),
                    ("Notes @left+Files", 1, "Untile", "F7"),
                    ("Notes @right+Files", 2, "Untile", "F8"),
                    ("Volumes /ram @max", 1, "Tile left", "F7"),
                    ("System", 2, "Tile right", "F8"),
                    ("Folder 3/9 @right+Notes", 3, "Show desktop", "F4")):
                viewer.draw(panel(status, 0))
                start = point(viewer.view.x + (98 if viewer.view.tile else 170), viewer.view.y+9)
                viewer.open_window_menu(start)
                menu = viewer.window_menu
                assert menu.actions[index] == (label, key)
                assert "Right-click title" in viewer.last
                left, top, right, bottom = viewer.panel.bbox("window-menu")
                assert 0 <= left < right <= viewer.picture.width()
                assert 14*3*scale <= top < bottom < 146*3*scale
                action = point(menu.x+10, menu.y+7+index*14)
                viewer.hover(action)
                assert menu.selected == index and viewer.panel.itemcget(f"menu-row-{index}", "fill")
                assert not viewer.busy and not out.getvalue()
                viewer.click(action)
                viewer.draw(frame)
                viewer.double_click(action)
                assert not viewer.busy and out.getvalue() == key+"\n"
                out.seek(0)
                out.truncate()

        title = point(70, 32)
        for status in ("Home Files", "Desktop Files", "Switcher Files", "Apps 2/3",
                       "Confirm id", "Output id 1/3", "Unknown"):
            viewer.draw(panel(status, 0))
            viewer.open_window_menu(title)
            expect()
        viewer.draw("W0 " + frame[2:])
        viewer.open_window_menu(title)
        expect()
        viewer.draw(panel("Folder 3/9 @right+Notes", 0))
        viewer.open_window_menu(point(40, 20))  # Inactive companion.
        expect()
        viewer.draw(frame)
        for invalid in (point(70, 50), point(208, 32), point(70, 32, 4), point(70, 32, 8)):
            viewer.open_window_menu(invalid)
            expect()
        viewer.click(title)
        viewer.open_window_menu(title)
        assert viewer.drag and not viewer.window_menu
        viewer.release(title)
        focus.return_value = None
        viewer.open_window_menu(title)
        expect()
        focus.return_value = viewer.root

        row = point(90, 53)
        assert viewer.view.key(90, 53) == "ROW 1"
        for cancel in (lambda: viewer.focus_out(None), lambda: viewer.draw(frame)):
            viewer.open_window_menu(title)
            assert viewer.window_menu.hit(90, 53) == 1
            cancel()
            viewer.click(row)
            viewer.double_click(row)
            expect()
        viewer.open_window_menu(title)
        viewer.inbox.put(frame)
        viewer.click(row)
        viewer.open_window_menu(title)
        expect()
        viewer.draw(viewer.inbox.get_nowait())
        viewer.open_window_menu(title)
        wheel_at(viewer, 70, 160, 120)
        press("Tab", 4)
        press("Left", 5)
        assert viewer.window_menu and not viewer.cycle
        viewer.click(point(220, 160))  # Dismiss, never exit to Shell.
        viewer.double_click(point(220, 160))
        expect()

        # Alt+F3 opens the menu without a pointer. Release Alt first on
        # the second press. Auto-repeat must not send System to the guest.
        for mask in (0x08, 0x20000):
            viewer.draw(frame)
            press("F3", mask)
            assert viewer.window_menu and viewer.window_menu.selected is None
            viewer.key(SimpleNamespace(keysym="F3", state=mask))
            viewer.key(SimpleNamespace(keysym="F3", state=0))
            viewer.key_release(SimpleNamespace(keysym="F3"))
            expect()
            press("F3", mask | 4)
            press("F3", mask | 1)
            expect()
            press("F3", mask)
            press("Down")
            press("Return")
            expect("F6\n")
            viewer.draw(frame)
            press("F3")
            expect("F3\n")

        for symbol, result in (("Escape", ""), ("Return", "F4\n"), ("F8", "F8\n")):
            viewer.draw(frame)
            viewer.open_window_menu(title)
            press("Down")
            assert viewer.window_menu.selected == 0
            press("Up")
            assert viewer.window_menu.selected == 3
            held = SimpleNamespace(keysym=symbol, state=0)
            viewer.key(held)
            expect(result)
            viewer.draw(frame)
            viewer.key(held)
            viewer.key_release(held)
            expect()


def check_placement_keys(viewer, desktop, legacy):
    ram = bytearray(28800)
    ram[146*160:147*160] = bytes.fromhex("33"*3 + "77"*10 + "33"*147)
    prefix = "W " + b64encode(ram).decode("ascii") + " UI GUI "
    viewer.wide_scale = 1
    out = StringIO()

    def draw(page):
        viewer.draw(prefix + page + " [HD]")

    def press(arrow, state=5, stamp=0):
        assert viewer.key(SimpleNamespace(keysym=arrow, state=state, time=stamp)) == "break"

    def release(arrow, stamp=0):
        viewer.key_release(SimpleNamespace(keysym=arrow, time=stamp))

    def tap(arrow, state=5):
        press(arrow, state)
        release(arrow)

    def expect(*keys):
        assert out.getvalue().splitlines() == list(keys), out.getvalue()
        out.seek(0)
        out.truncate()

    with redirect_stdout(out):
        # Actions depend on the foreground status, including a floating
        # window at x=0 and a maximized window with an unknown prior side.
        for page, keys in (
                ("Volumes /ram", ("F7", "F8", "F6", None)),
                ("Folder 2/9 @0,14", ("F7", "F8", "F6", None)),
                ("Preview 1/2 @left+Notes", (None, "F8", "F6", "F7")),
                ("Notes @right+Files", ("F7", None, "F6", "F8")),
                ("System @max", ("F7", "F8", None, "F6"))):
            for arrow, key in zip(("Left", "Right", "Up", "Down"), keys):
                draw(page)
                assert "Ctrl+Shift+Arrows" in viewer.hint.cget("text")
                tap(arrow)
                assert viewer.busy == bool(key)
                if not key:
                    tap(arrow)
                expect(*([key] if key else []))

        # A held Down restores only one level. A second chord started while
        # reading that response must not execute when it eventually arrives.
        draw("Notes @max")
        press("Down")
        press("Left")
        draw("Notes @right+Files")
        for _ in range(20):
            press("Down")
            press("Left")
        press("Down", 0)
        release("Left")
        release("Down", 123)
        press("Down", 5, 123)  # Same-time release/press pair under X11.
        release("Down", 124)
        expect("F6")
        tap("Down", 7)  # Caps Lock does not change the chord.
        expect("F8")
        draw("Notes @15,21")
        tap("Down")
        expect()

        # Mouse movement and the task switcher own their gestures.
        viewer.click(SimpleNamespace(x=60*3, y=30*3))
        assert viewer.drag
        tap("Up")
        viewer.focus_out(None)
        press("Tab", 4)
        draw("Switcher Files")
        tap("Left")
        press("Escape", 0)
        release("Control_L")
        draw("Notes")
        expect("F5", "TASK Files CANCEL")

        # No repeat on focus return. A fresh modifier press recovers even
        # if a release happened in another application.
        draw("Notes @max")
        press("Down")
        viewer.focus_out(None)
        draw("Notes @left")
        press("Down")
        release("Down")
        expect("F6")
        draw("Notes @max")
        press("Down")
        viewer.focus_out(None)
        viewer.key(SimpleNamespace(keysym="Control_L"))
        draw("Notes @left")
        tap("Down")
        release("Control_L")
        expect("F6", "F7")

        dock = bytearray(28800)
        dock[147*160+44:147*160+116] = b"\x11"*72
        old = "W " + b64encode(dock).decode("ascii") + " UI GUI "
        blocked = [legacy, desktop, "W0 " + prefix[2:] + "Notes [HD]",
                   "W0 " + prefix[2:] + "Notes @max [HD]",
                   old + "System [HD]", old + "System @left [HD]",
                   "T " + b64encode(b" \x07"*2400).decode("ascii") + " UI TUI Home Files"]
        blocked.extend(prefix + page + " [HD]" for page in (
            "Home Notes", "Desktop System", "Switcher Files", "Apps 1/3",
            "Confirm app", "Output app 1/1", "Notes @right+Notes"))
        for frame in blocked:
            viewer.draw(frame)
            assert "Ctrl+Shift+Arrows" not in viewer.hint.cget("text")
            for arrow in ("Left", "Right", "Up", "Down"):
                tap(arrow)
            assert not viewer.busy
        expect()

        # Normal arrows still repeat. Adding modifiers to an arrow already
        # held for navigation cannot suddenly move a window.
        for state in (0, 0, 5):
            draw("Notes")
            press("Right", state)
        release("Right")
        tap("Up", 1)
        draw("Notes")
        tap("Left", 4)
        expect("RightArrow", "RightArrow", "UpArrow", "LeftArrow")


def check_workspace_keys(viewer, desktop, legacy):
    pair = panel("Preview 2/2 @left+Notes", 0)
    hidden = panel("Desktop Files", 0, hidden=True)
    out = StringIO()

    def press(symbol, state, stamp=0):
        event = SimpleNamespace(keysym=symbol, state=state, time=stamp)
        assert viewer.key(event) == "break"

    def release(symbol, stamp=0):
        viewer.key_release(SimpleNamespace(keysym=symbol, time=stamp))

    def tap(symbol, state):
        press(symbol, state)
        release(symbol)

    def expect(*keys):
        assert out.getvalue().splitlines() == list(keys), out.getvalue()
        out.seek(0)
        out.truncate()

    with redirect_stdout(out), patch.object(viewer.root, "focus_displayof",
                                            return_value=viewer.root) as focus:
        viewer.wide_scale = 1
        viewer.draw(pair)
        assert "Ctrl+D" in viewer.hint.cget("text") and "Alt+Left/Right" in viewer.last
        viewer.key(SimpleNamespace(keysym="Control_R"))
        press("d", 0)
        release("Control_R")
        viewer.draw(hidden)
        press("D", 0)
        release("d", 91)
        press("d", 4, 91)  # X11 auto-repeat across the reply.
        release("d", 92)
        expect("F4")
        tap("D", 6)  # Caps Lock
        viewer.draw(pair)
        expect("F4")
        for page, slot, symbol, alt, target in (
                ("Folder 2/9 @left+Notes", 0, "Right", 8, "F2"),
                ("Notes @right+Files", 1, "Left", 0x20000, "F1"),
                ("Notes @left+System", 1, "Right", 0x20000, "F3"),
                ("System @right+Notes", 2, "Left", 8, "F2")):
            viewer.draw(panel(page, slot))
            tap("Left" if symbol == "Right" else "Right", alt)
            assert not viewer.busy
            press(symbol, alt)
            viewer.draw(pair)
            press(symbol, 0)
            release(symbol)
            expect(target)

        # Parent from a preview reselects its file. Another press goes
        # up one directory. Ctrl+R only refreshes a focused directory.
        listing = panel("Folder 2/9 @left+Notes", 0)
        viewer.draw(pair)
        assert "Alt+Up Parent" in viewer.last and "Ctrl+R Refresh" not in viewer.last
        tap("r", 4)
        press("Up", 8)
        viewer.draw(listing)
        assert "Ctrl+R Refresh" in viewer.last
        press("Up", 0)
        release("Up", 103)
        press("Up", 0x20000, 103)
        release("Up", 104)
        expect("Backspace")
        press("R", 6)
        viewer.draw(listing)
        tap("r", 0)
        expect("R")
        tap("Up", 0x20000)
        expect("Backspace")
        viewer.draw(panel("Folder 0/0 - Empty folder @max", 0))
        tap("r", 4)
        expect("R")
        for frame in (legacy, desktop, panel("Volumes /ram", 0), hidden, panel("Notes @right+Files", 1),
                      panel("Folder 2/9", 0, tag="W0"), panel("Folder 2/9", 0, torn=True),
                      panel("Switcher Files", 0), panel("Confirm id", 0), panel("Output wc 1/1", 0)):
            viewer.draw(frame)
            assert "Alt+Up Parent" not in viewer.last
            press("Up", 8)
            press("r", 4)
            viewer.draw(listing)
            tap("Up", 0)
            tap("r", 0)
            expect()
        for state in (9, 12):
            tap("Up", state)
        for state in (5, 12):
            tap("r", state)
        viewer.inbox.put(pair)
        tap("Up", 8)
        tap("r", 4)
        viewer.inbox.get_nowait()
        focus.return_value = None
        tap("Up", 8)
        tap("r", 4)
        focus.return_value = viewer.root
        viewer.busy = True
        tap("Up", 8)
        tap("r", 4)
        viewer.draw(listing)
        expect()

        # No command into a missing half or a duplicate, unmarked or
        # legacy frame. Never fall back to a plain D or Left/Right.
        for page in ("Notes", "Notes @right", "Notes @max"):
            viewer.draw(panel(page, 1))
            tap("Left", 8)
            tap("Right", 8)
            expect()
        for frame in (legacy, desktop, panel("Home Notes", 1), panel("Switcher System", 2),
                      panel("Apps 1/3", 0), panel("Confirm id", 0), panel("Clear Recent", 0),
                      panel("Output wc 1/1", 0), panel("Notes @right+Notes", 1),
                      panel("Notes @right+Files", 1, tag="W0"), panel("Desktop Notes", 1),
                      panel("Notes @right+Files", 1, torn=True)):
            viewer.draw(frame)
            assert "Ctrl+D" not in viewer.hint.cget("text")
            press("d", 4)
            press("Left", 8)
            viewer.draw(pair)
            tap("d", 0)
            tap("Left", 0)
            expect()

        viewer.draw(panel("Apps 1/3", 0))
        tap("d", 0)
        tap("d", 4)
        tap("Right", 8)
        assert viewer.filter_text == "d"
        tap("Escape", 0)
        expect()

        viewer.draw(pair)
        for state in (5, 8 | 4):
            tap("d", state)
        for state in (9, 8 | 4):
            tap("Right", state)
        viewer.inbox.put(hidden)
        tap("d", 4)
        tap("Right", 8)
        viewer.inbox.get_nowait()
        focus.return_value = None
        tap("d", 4)
        tap("Right", 8)
        focus.return_value = viewer.root
        viewer.open_window_menu()
        tap("d", 4)
        tap("Right", 8)
        assert viewer.window_menu
        viewer.dismiss_window_menu()
        viewer.busy = True  # Redraw or modal note editor.
        press("d", 4)
        press("Right", 8)
        viewer.draw(pair)
        tap("d", 0)
        tap("Right", 0)
        expect()

        viewer.draw(panel("System", 2))
        viewer.click(SimpleNamespace(x=60*3, y=30*3))
        assert viewer.drag
        tap("d", 4)
        viewer.focus_out(None)
        viewer.draw(pair)
        tap("F2", 8)
        tap("d", 4)
        tap("Right", 8)
        viewer.draw(panel("Apps 1/4", 0))
        assert viewer.filter_text == ""
        tap("Escape", 0)
        expect("F9")
        viewer.draw(pair)

        # Modifier changes midway through ordinary navigation cannot
        # trigger a workspace shortcut. Plain navigation still repeats.
        for key, modifier, token in (("d", 4, "D"), ("Right", 8, "RightArrow"),
                                     ("Up", 8, "UpArrow"), ("r", 4, "R")):
            press(key, 0)
            viewer.draw(pair)
            press(key, 0)
            viewer.draw(pair)
            tap(key, modifier)
            expect(token, token)
            press(key, 0)
            release(key, 123)
            viewer.draw(pair)
            press(key, modifier, 123)
            release(key, 124)
            expect(token)


def check_launcher_keys(viewer, desktop, legacy):
    viewer.wide_scale = 1
    home = panel("Home Shell", 0)
    apps = panel("Apps 1/3", 0)
    out = StringIO()

    def press(key, state=4, stamp=0):
        assert viewer.key(SimpleNamespace(keysym=key, state=state, time=stamp)) == "break"

    def release(key, stamp=0):
        viewer.key_release(SimpleNamespace(keysym=key, time=stamp))

    def tap(key, state=4):
        press(key, state)
        release(key)

    with redirect_stdout(out), patch.object(viewer.root, "focus_displayof",
                                            return_value=viewer.root) as focus, \
            patch.object(simpledialog, "askstring", return_value="test-app") as ask:
        # Reject legacy, unrecognized and modal frames. A repeat after a
        # fresh readback must never open the selected Shell item.
        dock = bytearray(28800)
        dock[147*160+44:147*160+116] = b"\x11"*72
        old = "W " + b64encode(dock).decode("ascii") + " UI GUI Home Files [HD]"
        for line in (desktop, legacy, old, panel("Home Files", 0, tag="W0"),
                     panel("Desktop Files", 0, tag="W0"), panel("Apps 1/3", 0, tag="W0"),
                     panel("Switcher Files", 0), panel("Confirm id", 0),
                     panel("Output id 1/1", 0), panel("Apps 4/3", 0)):
            viewer.draw(line)
            assert "Ctrl+Space" not in viewer.hint.cget("text")
            assert "Alt+F2 Search" not in viewer.last
            tap("F2", 8)
            tap("f")
            press("space")
            assert not viewer.busy
            viewer.draw(home)
            tap("space", 0)
            assert not viewer.busy

        viewer.draw(panel("System", 2))
        viewer.click(SimpleNamespace(x=60*3, y=30*3))
        assert viewer.drag
        tap("space")
        viewer.focus_out(None)
        viewer.draw(apps)
        focus.return_value = None
        tap("f")
        tap("space")
        focus.return_value = viewer.root
        for state in (5, 4 | 8, 4 | 0x20000):
            tap("f", state)
            tap("space", state)
        viewer.inbox.put(home)
        tap("f")
        tap("space")
        viewer.draw(viewer.inbox.get_nowait())
        tap("f")
        ask.assert_not_called()
        assert not viewer.busy and not out.getvalue()

        assert "Ctrl+Space" in viewer.hint.cget("text")
        viewer.key(SimpleNamespace(keysym="Control_R"))
        press("space", 0)
        release("Control_R")
        assert viewer.busy
        press("f")  # No search while a new frame is in flight.
        viewer.draw(apps)
        assert "Ctrl+F" in viewer.hint.cget("text")
        tap("f")
        release("space", 180)
        press("space", 0, 180)  # X11 synthesized auto-repeat.
        release("space", 181)
        ask.assert_not_called()
        assert not viewer.busy and out.getvalue() == "F9\n"

        press("F", 6)  # Ctrl with Caps Lock on.
        assert viewer.busy
        viewer.draw(panel("Apps 1/1", 0))
        tap("f", 0)
        ask.assert_called_once()
        for value in (None, "../id", "id -u", "z"*23):
            ask.return_value = value
            tap("f")
            assert not viewer.busy
        ask.return_value = ""
        tap("f")
        viewer.draw(apps)
        press("space")  # F9 toggles the launcher closed.
        viewer.draw(home)
        tap("space", 0)
        assert not viewer.busy
        tap("space", 0)  # A fresh plain press still opens the selection.
        assert out.getvalue() == "F9\nFIND test-app\nFIND\nF9\nSpacebar\n"


def check_quick_search(viewer, legacy):
    # Run a search across a slow frame. The viewer can collect text early,
    # but must never submit, navigate or activate a result on readback.
    home = panel("Home Files", 0)
    apps = panel("Apps 1/3", 0)
    out = StringIO()

    def tap(symbol, state=0, char=""):
        event = SimpleNamespace(keysym=symbol, state=state, char=char)
        viewer.key(event)
        viewer.key_release(event)

    def expect(draft, sent=""):
        assert viewer.filter_text == draft, viewer.filter_text
        assert bool(viewer.panel.find_withtag("app-filter")) == (draft is not None)
        assert out.getvalue() == sent, out.getvalue()
        out.seek(0)
        out.truncate()

    with redirect_stdout(out), patch.object(viewer.root, "focus_displayof",
                                            return_value=viewer.root) as focus, \
            patch.object(simpledialog, "askstring") as dialog:
        for scale, alt in ((1, 8), (2, 0x20000)):
            viewer.wide_scale = scale
            viewer.draw(panel("Folder 3/9 @left+Notes", 0))
            assert "Alt+F2 Search" in viewer.last
            viewer.key(SimpleNamespace(keysym="F2", state=alt))
            assert viewer.opening_search and viewer.busy
            expect("", "F9\n")
            for c in "q3x":
                tap(c, char=c)
            tap("BackSpace")
            tap("slash", char="/")
            tap("F10")
            viewer.click(SimpleNamespace(x=80*3*scale, y=65*3*scale))
            viewer.key(SimpleNamespace(keysym="Return", state=0))
            expect("q3")
            viewer.draw(apps)
            assert not viewer.busy and not viewer.opening_search
            tap("F2")  # Still held from Alt+F2.
            tap("Return")  # Held across the reply.
            tap("F2", alt)
            expect("q3")
            tap("a", char="a")
            tap("Return")
            expect(None, "FIND q3a\n")
            viewer.draw(panel("Apps 0/0 Recent", 0))
            tap("F2", alt)
            expect("")
            tap("Escape")
            expect(None)

            # A slow launcher reply must preserve both halves of the draft.
            viewer.draw(home)
            tap("F2", alt)
            for c in "urxencode":
                tap(c, char=c)
            tap("Home")
            tap("Right")
            tap("Right")
            tap("Delete")
            tap("Return")
            expect("urencode", "F9\n")
            x = viewer.panel.coords("filter-caret")[0]
            viewer.draw(apps)
            assert viewer.panel.coords("filter-caret")[0] == x
            tap("l", char="l")
            expect("urlencode")
            tap("Return")
            expect(None, "FIND urlencode\n")

        for line in (home, panel("Desktop Notes", 1), panel("Notes @max", 1)):
            viewer.draw(line)
            tap("F2", 8)
            tap("x", char="x")
            tap("Escape")
            viewer.draw(apps)
            expect(None, "F9\n")
            viewer.draw(line)
            tap("F2", 8)
            viewer.focus_out(None)
            viewer.draw(apps)
            expect(None, "F9\n")

        # One shot only. A missing or unexpected reply discards the draft.
        for line in (home, legacy, panel("Apps 1/3", 0, tag="W0"), panel("Apps 2/3", 0),
                     panel("Apps 1/2 Pinned", 0), panel("Confirm id", 0)):
            viewer.draw(home)
            tap("F2", 8)
            tap("q", char="q")
            viewer.draw(line)
            expect(None, "F9\n")
            viewer.draw(apps)
            expect(None)

        for line in (legacy, panel("Home Files", 0, tag="W0"), panel("Switcher Files", 0),
                     panel("Clear Recent", 0), panel("Confirm id", 0), panel("Output id 1/1", 0)):
            viewer.draw(line)
            viewer.key(SimpleNamespace(keysym="F2", state=8))
            viewer.draw(home)
            tap("F2")
            expect(None)

        viewer.draw(panel("System", 2))
        viewer.click(SimpleNamespace(x=60*6, y=30*6))
        assert viewer.drag
        tap("F2", 8)
        expect(None)
        viewer.focus_out(None)
        viewer.draw(panel("Notes", 1))
        for state in (8 | 1, 0x20000 | 4):
            tap("F2", state)
        viewer.inbox.put(home)
        tap("F2", 8)
        viewer.inbox.get_nowait()
        focus.return_value = None
        tap("F2", 8)
        focus.return_value = viewer.root
        viewer.open_window_menu()
        assert viewer.window_menu
        tap("F2", 8)
        assert viewer.window_menu
        viewer.dismiss_window_menu()
        viewer.busy = True
        tap("F2", 8)
        viewer.draw(apps)
        expect(None)
        dialog.assert_not_called()
        viewer.draw(home)
        tap("F2")  # An independent plain F2 still selects Notes.
        expect(None, "F2\n")


def check_inline_filter(viewer, legacy):
    apps = panel("Apps 1/3", 0)
    results = panel("Apps 1/1", 0)
    review = panel("Confirm id", 0)
    out = StringIO()

    def press(key, state=0, char=None, stamp=0):
        event = SimpleNamespace(keysym=key, state=state, time=stamp)
        if char is not None:
            event.char = char
        viewer.key(event)

    def release(key, stamp=0):
        viewer.key_release(SimpleNamespace(keysym=key, time=stamp))

    def tap(key, state=0, char=None):
        press(key, state, char)
        release(key)

    def expect(text=None, sent=""):
        assert viewer.filter_text == text, (viewer.filter_text, text)
        assert bool(viewer.panel.find_withtag("app-filter")) == (text is not None)
        if text is not None:
            assert viewer.panel.itemcget("filter-value", "text") == text
        assert out.getvalue() == sent and viewer.busy == bool(sent), out.getvalue()
        out.seek(0)
        out.truncate()

    with redirect_stdout(out), patch.object(viewer.root, "focus_displayof",
                                            return_value=viewer.root) as focus, \
            patch.object(simpledialog, "askstring", return_value="id") as ask:
        for scale in (1, 2):
            unit = 3*scale
            viewer.wide_scale = scale
            viewer.draw(apps)
            assert "Type to filter" in viewer.hint.cget("text")
            for c in "WaSdRqETgM12345678":
                tap(c, int(c.isupper()), c)
            for key, c in zip(("period", "underscore", "plus", "minus"), "._+-"):
                tap(key, 1 if c in "_+" else 0, c)
            tap("z")  # Over the 22 character limit.
            expect("WaSdRqETgM12345678._+-")
            x, top, _, bottom = viewer.panel.coords("filter-caret")
            assert 48*unit < x < 195*unit and 40*unit < top < bottom < 56*unit
            assert "22/22" in viewer.status.cget("text")
            tap("Left")
            before = viewer.panel.coords("filter-caret")[0]
            assert 48*unit < before < x
            tap("z")  # Inserting in the middle still enforces the limit.
            expect("WaSdRqETgM12345678._+-")
            assert viewer.panel.coords("filter-caret")[0] == before
            tap("End")
            tap("Right")
            tap("Delete")
            assert viewer.panel.coords("filter-caret")[0] == x
            tap("BackSpace")
            for invalid in ("/", "\n", "\u0100", "a\nb"):
                tap("slash", char=invalid)
            for key in ("space", "F10", "Down", "Tab"):
                tap(key)
            wheel_at(viewer, 100, 65, 120)
            expect("WaSdRqETgM12345678._+")
            press("Escape")
            tap("Escape")  # A held Esc cannot also close Apps.
            expect()
            assert viewer.status.cget("text") == viewer.last
            tap("i")
            press("d")
            tap("d")
            expect("id")
            press("Return", char="\r")
            expect(sent="FIND id\n")
            press("space")
            press("KP_Enter")
            press("F10")
            viewer.draw(results)
            for key in ("space", "KP_Enter"):
                tap(key)  # Rejected before the result must stay rejected.
            release("Return", 95)
            press("Return", stamp=95)  # X11 auto-repeat after readback.
            release("Return", 96)
            expect()
            tap("Return")
            expect(sent="Enter\n")
            viewer.draw(review)
            tap("F10")  # Still held from Apps. Never launch a binary.
            expect()

            # Delete within Recent edits the draft, never the launch history.
            viewer.draw(panel("Apps 2/4 Recent", 0))
            for c in "ddxte":
                tap(c)
            tap("Home")
            tap("Left")
            tap("BackSpace")
            expect("ddxte")
            assert viewer.panel.coords("filter-caret")[0] == 48*unit
            tap("Right")
            tap("Right")
            mid = viewer.panel.coords("filter-caret")[0]
            tap("End")
            field = SimpleNamespace(x=int(mid), y=55*unit)
            viewer.hover(field)
            assert viewer.panel.cget("cursor") == "xterm"
            viewer.click(field)
            assert viewer.panel.coords("filter-caret")[0] == mid
            tap("Delete")
            tap("b")
            tap("BackSpace")
            tap("a")
            expect("ddate")
            viewer.click(SimpleNamespace(x=194*unit, y=40*unit))
            tap("minus", char="-")
            expect("ddate-")
            viewer.click(SimpleNamespace(x=31*unit, y=40*unit))
            tap("minus", char="-")
            expect("-ddate-")
            tap("BackSpace")
            tap("End")
            tap("BackSpace")
            press("Delete")
            tap("Return")
            expect(sent="FIND ddate\n")
            viewer.draw(panel("Apps 1/1 Recent", 0))
            tap("Delete")  # A repeat after readback must not clear Recent.
            expect()

        viewer.draw(panel("Apps 0/0", 0))
        tap("x")
        tap("BackSpace")
        tap("BackSpace")
        expect("")
        tap("KP_Enter")
        expect(sent="FIND\n")
        viewer.draw(apps)
        tap("space")
        expect(sent="Spacebar\n")
        viewer.draw(apps)
        for state in (4, 8, 0x20000):
            tap("q", state, "q")
        tap("q", char="\u0100")
        tap("KP_3", char="")
        expect()
        tap("x")
        clear = SimpleNamespace(x=210*unit, y=45*unit)
        viewer.click(clear)
        expect("")
        row = SimpleNamespace(x=50*unit, y=70*unit)
        viewer.click(row)
        viewer.double_click(row)
        expect()
        tap("x")
        viewer.send("Enter")  # Open toolbar button dismisses the draft.
        expect()
        tap("x")
        viewer.focus_out(None)
        focus.return_value = None
        tap("w")
        tap("Return")
        expect()
        focus.return_value = viewer.root
        tap("x")
        viewer.inbox.put(review)
        press("Return")
        viewer.draw(viewer.inbox.get_nowait())
        tap("Return")
        expect()
        ask.assert_not_called()
        viewer.draw(apps)
        tap("i")
        tap("f", 4)
        assert ask.call_args.kwargs["initialvalue"] == "i"
        expect(sent="FIND id\n")
        viewer.draw(results)
        tap("x")
        tap("space", 4)
        expect(sent="F9\n")
        for line in (legacy, panel("Apps 1/3", 0, tag="W0"), panel("Apps 4/3", 0),
                     panel("Switcher Files", 0), review, panel("Output id 1/1", 0)):
            viewer.draw(line)
            assert "Type to filter" not in viewer.hint.cget("text")
            tap("x", char="x")
            expect()
        viewer.draw(panel("Apps 1/3", 0, tag="W0"))
        tap("w")
        expect(sent="W\n")


def check_filter_selection(viewer):
    home, apps = panel("Home Files", 0), panel("Apps 1/3", 0)
    out = StringIO()

    def tap(key, state=0):
        event = SimpleNamespace(keysym=key, state=state)
        viewer.key(event)
        viewer.key_release(event)

    def expect(text, selected="", sent=""):
        assert viewer.filter_text == text, (viewer.filter_text, text)
        assert bool(viewer.panel.find_withtag("filter-selection")) == bool(selected)
        if text is not None:
            a, b = sorted((viewer.filter_anchor, viewer.filter_cursor))
            assert text[a:b] == selected
        assert out.getvalue() == sent, out.getvalue()
        out.seek(0)
        out.truncate()

    with redirect_stdout(out), patch.object(viewer.root, "focus_displayof", return_value=viewer.root) as focus, \
            patch.object(viewer.root, "clipboard_get", return_value="mini") as clipboard, \
            patch.object(simpledialog, "askstring") as ask:
        for scale in (1, 2):
            viewer.wide_scale = scale
            viewer.draw(home)
            tap("F2", 8)
            for c in "xxsed":
                tap(c)
            tap("Home")
            tap("Right", 1)
            tap("Right", 1)
            tap("v", 4)
            expect("xxsed", "xx", "F9\n")
            viewer.draw(apps)
            expect("xxsed", "xx")
            assert "Ctrl+V" in viewer.status.cget("text")
            for state in (5, 12, 0x20004):
                tap("v", state)
            viewer.inbox.put(home)
            tap("v", 4)
            viewer.inbox.get_nowait()
            focus.return_value = None
            tap("v", 4)
            focus.return_value = viewer.root
            clipboard.assert_not_called()
            v = SimpleNamespace(keysym="v", state=4)
            viewer.key(v)
            viewer.key(v)
            viewer.key_release(v)
            clipboard.assert_called_once_with()
            expect("minised")
            tap("Home", 1)
            expect("minised", "mini")
            x1, _, x2, _ = viewer.panel.coords("filter-selection")
            assert x1 == 48*3*scale < x2 < 195*3*scale
            tap("Right")
            assert viewer.filter_cursor == 4
            tap("End", 1)
            expect("minised", "sed")
            tap("Left")
            assert viewer.filter_cursor == 4
            viewer.click(SimpleNamespace(x=int(x1), y=48*3*scale, state=1))
            expect("minised", "mini")
            tap("BackSpace")
            expect("sed")
            tap("v", 4)
            expect("minised")
            tap("a", 4)
            expect("minised", "minised")
            tap("d")
            expect("d")
            tap("a", 4)
            tap("Delete")
            expect("")
            tap("v", 4)
            tap("Return")
            expect(None, sent="FIND mini\n")
            clipboard.reset_mock()

            viewer.draw(apps)
            name = "mini-sed.v2"
            for c in name:
                tap(c)
            left, y = viewer.panel.coords("filter-value")
            font = viewer.panel.itemcget("filter-value", "font")

            def point(i, state=0x100):
                x = left + viewer.root.tk.call("font", "measure", font, name[:i])
                return SimpleNamespace(x=int(x)+1, y=int(y), state=state)

            viewer.click(point(5, 0))
            viewer.hover(point(8))
            expect(name, "sed")
            viewer.hover(point(2))
            expect(name, "ni-")
            viewer.release(point(0))
            expect(name, "mini-")
            viewer.click(point(7, 1))
            viewer.release(point(8))
            expect(name, "sed")
            viewer.double_click(point(6, 0))
            viewer.hover(point(10))
            expect(name, "sed.v2")
            viewer.release(point(1))
            expect(name, "mini-sed")
            tap("x")
            expect("x.v2")
            tap("z", 4)
            expect(name, "mini-sed")
            viewer.click(point(5, 0))
            viewer.hover(SimpleNamespace(x=210*3*scale, y=int(y), state=0x100))
            expect(name, "sed.v2")
            viewer.release(SimpleNamespace(x=-5, y=65*3*scale))
            expect(name, "mini-")
            assert viewer.filter_drag is None
            viewer.click(point(1, 0))
            viewer.inbox.put(home)
            viewer.hover(point(8))
            viewer.inbox.get_nowait()
            viewer.release(point(8))
            expect(name)
            viewer.click(point(2, 0))
            tap("Home")
            viewer.release(point(8))
            assert viewer.filter_cursor == 0
            viewer.click(point(4, 0))
            viewer.focus_out(None)
            viewer.release(point(8))
            expect(None)
            clipboard.assert_not_called()

        viewer.draw(panel("Apps 2/4 Recent", 0))
        for c in "sed":
            tap(c)
        tap("Left", 1)
        for bad in ("", "a b", "x/F10", "x\nF10", "\u0100", "a"*21, "b"*23):
            clipboard.return_value = bad
            tap("v", 4)
            expect("sed", "d")
            assert "Paste rejected" in viewer.status.cget("text")
        clipboard.side_effect = tk.TclError("no text")
        tap("v", 4)
        expect("sed", "d")
        clipboard.side_effect = None
        clipboard.return_value = "z"*20
        tap("v", 4)
        expect("se"+"z"*20)
        tap("a", 4)
        clipboard.return_value = "abc._+-9"
        tap("v", 4)
        expect("abc._+-9")

        # A nested event while obtaining clipboard text can invalidate the
        # target, even if another draft has identical contents.
        def change_draft():
            tap("Return")
            viewer.focus_out(None)
            viewer.draw(apps)
            tap("x")
            return "stale"

        tap("a", 4)
        tap("x")
        clipboard.side_effect = change_draft
        tap("v", 4)
        expect("x")
        clipboard.side_effect = lambda: viewer.focus_out(None) or "stale"
        tap("v", 4)
        expect(None)
        assert not viewer.busy
        ask.assert_not_called()


def check_filter_copy_cut(viewer, legacy):
    home, apps = panel("Home Files", 0), panel("Apps 1/3", 0)
    out = StringIO()

    def tap(key, state=0):
        event = SimpleNamespace(keysym=key, state=state)
        viewer.key(event)
        viewer.key_release(event)

    def snapshot():
        return viewer.filter_state(), tuple(viewer.filter_undo), tuple(viewer.filter_redo)

    with redirect_stdout(out), patch.object(viewer.root, "focus_displayof", return_value=viewer.root) as focus, \
            patch.object(viewer.root, "clipboard_get") as read, \
            patch.object(viewer.root, "clipboard_clear") as clear, \
            patch.object(viewer.root, "clipboard_append") as write, \
            patch.object(simpledialog, "askstring") as ask:
        # No draft, no clipboard. In particular, a confirmation card must
        # never mistake Ctrl+C/X for Ctrl+V or Ctrl+Up in the argument editor.
        for line in (home, legacy, panel("Apps 1/3", 0, tag="W0"), apps,
                     panel("Clear Recent", 0), panel("Confirm id Args", 0)):
            viewer.draw(line)
            tap("c", 4)
            tap("x", 4)
            assert viewer.filter_text is None and not viewer.busy
        ask.assert_not_called()
        assert not out.getvalue()

        # Adding Ctrl to a key held before the draft is not a fresh copy.
        viewer.draw(home)
        viewer.key(SimpleNamespace(keysym="c", state=0))
        viewer.draw(apps)
        tap("q")
        tap("a", 4)
        tap("c", 4)
        clear.assert_not_called()
        write.assert_not_called()

        for scale in (1, 2):
            viewer.wide_scale = scale
            viewer.draw(home)
            tap("F2", 8)
            for c in "mini-sed":
                tap(c)
            tap("Left", 5)
            tap("c", 4)
            held = SimpleNamespace(keysym="x", state=4, time=77)
            viewer.key(held)
            viewer.draw(apps)
            viewer.key(held)
            viewer.key_release(held)
            viewer.key(held)  # X11 auto-repeat at the same timestamp.
            viewer.key_release(held)
            assert viewer.filter_state() == ("mini-sed", 5, 8)
            assert out.getvalue() == "F9\n"
            out.seek(0)
            out.truncate()
            assert all(k in viewer.status.cget("text") for k in ("Ctrl+C", "Ctrl+X", "Ctrl+V"))
            assert viewer.status.winfo_reqwidth() <= viewer.picture.width()
            for state in (5, 12, 0x20004):
                tap("c", state)
                tap("x", state)
            focus.return_value = None
            tap("x", 4)
            focus.return_value = viewer.root
            viewer.inbox.put(home)
            tap("c", 4)
            viewer.inbox.get_nowait()
            viewer.busy = True
            tap("x", 4)
            viewer.busy = False
            clear.assert_not_called()
            write.assert_not_called()

            # A reversed selection is copied in text order. Redo remains
            # available and repeating the key is not a second clipboard write.
            tap("q")
            tap("z", 4)
            before = snapshot()
            copy = SimpleNamespace(keysym="C", state=6)  # Caps Lock
            viewer.key(copy)
            viewer.key(copy)
            viewer.key_release(copy)
            clear.assert_called_once_with()
            write.assert_called_once_with("sed")
            assert snapshot() == before
            tap("y", 4)
            assert viewer.filter_state() == ("mini-q", 6, 6)
            tap("z", 4)
            assert snapshot() == before
            clear.reset_mock()
            write.reset_mock()

            # A failed clear or write leaves the same text, selection and
            # history. Only a successful cut becomes one undoable edit.
            clear.side_effect = tk.TclError("clipboard unavailable")
            tap("x", 4)
            assert "failed" in viewer.status.cget("text") and snapshot() == before
            write.assert_not_called()
            clear.side_effect = None
            write.side_effect = tk.TclError("write denied")
            tap("x", 4)
            assert snapshot() == before and not viewer.busy
            write.side_effect = None
            clear.reset_mock()
            write.reset_mock()
            tap("x", 4)
            assert viewer.filter_state() == ("mini-", 5, 5) and not viewer.filter_redo
            tap("x", 4)  # Empty selection must not clear the clipboard.
            tap("c", 4)
            tap("z", 4)
            assert viewer.filter_state() == ("mini-sed", 5, 8)
            tap("Z", 5)
            assert viewer.filter_state() == ("mini-", 5, 5)
            clear.assert_called_once_with()
            write.assert_called_once_with("sed")
            clear.reset_mock()
            write.reset_mock()
            assert not out.getvalue()

        # Cutting the whole search leaves a blank draft. It must not send
        # FIND, and undo must restore the forward selection.
        tap("a", 4)
        tap("X", 6)
        assert viewer.filter_text == "" and not out.getvalue()
        tap("z", 4)
        assert viewer.filter_state() == ("mini-", 5, 0)
        write.assert_called_once_with("mini-")
        write.reset_mock()

        # Tk can dispatch events between clearing and appending and while
        # writing. Never apply a pending cut to a newer, identical field.
        before = snapshot()
        clear.side_effect = lambda: viewer.inbox.put(home)
        tap("x", 4)
        viewer.inbox.get_nowait()
        write.assert_not_called()
        assert snapshot() == before
        clear.side_effect = None

        def replace_frame(text):
            tap("Return")
            viewer.draw(apps)
            for c in text:
                tap(c)
            tap("a", 4)

        write.side_effect = replace_frame
        tap("x", 4)
        write.assert_called_once_with("mini-")
        assert viewer.filter_state() == ("mini-", 5, 0) and not viewer.busy
        write.side_effect = lambda text: viewer.focus_out(None)
        tap("x", 4)
        assert viewer.filter_text is None and not viewer.busy and not out.getvalue()
        read.assert_not_called()
        ask.assert_not_called()


def check_filter_history(viewer):
    home, apps = panel("Home Files", 0), panel("Apps 1/3", 0)
    out = StringIO()

    def tap(key, state=0):
        event = SimpleNamespace(keysym=key, state=state)
        viewer.key(event)
        viewer.key_release(event)

    def expect(text=None, cursor=0, anchor=None, sent=""):
        if anchor is None:
            anchor = cursor
        assert (viewer.filter_text, viewer.filter_cursor, viewer.filter_anchor) == (text, cursor, anchor)
        assert bool(viewer.panel.find_withtag("filter-selection")) == (cursor != anchor)
        assert bool(viewer.panel.find_withtag("app-filter")) == (text is not None)
        if text is None:
            assert not viewer.filter_undo and not viewer.filter_redo
        else:
            assert viewer.panel.itemcget("filter-value", "text") == text
        assert out.getvalue() == sent, out.getvalue()
        out.seek(0)
        out.truncate()

    with redirect_stdout(out), patch.object(viewer.root, "focus_displayof", return_value=viewer.root) as focus, \
            patch.object(viewer.root, "clipboard_get", return_value="mini") as clipboard, \
            patch.object(simpledialog, "askstring") as ask:
        for scale in (1, 2):
            viewer.wide_scale = scale
            viewer.draw(home)
            tap("F2", 8)
            for c in "abx":
                tap(c)
            tap("z", 4)
            tap("Return")  # Opening Apps still blocks submission.
            expect("ab", 2, sent="F9\n")
            viewer.draw(apps)
            expect("ab", 2)
            assert all(k in viewer.status.cget("text") for k in ("Ctrl+Z", "Ctrl+Y"))
            assert viewer.status.winfo_reqwidth() <= viewer.picture.width()
            if scale == 1:
                font = viewer.status.cget("font")
                try:
                    viewer.status.config(font=("Consolas", -32))
                    tap("Left")
                    hint = viewer.status.cget("text")
                    assert "Ctrl+Z" in hint and "Ctrl+Y" in hint and "Undo" not in hint
                    assert viewer.status.winfo_reqwidth() <= viewer.picture.width()
                finally:
                    viewer.status.config(font=font)
            tap("y", 4)
            tap("Left", 1)
            expect("abx", 2, 3)
            selected = viewer.panel.coords("filter-selection")
            tap("v", 4)
            expect("abmini", 6)
            # Windows and X11 repeats may not consume two undo steps.
            z = SimpleNamespace(keysym="z", state=4, time=50)
            viewer.key(z)
            viewer.key(z)
            viewer.key_release(z)
            viewer.key(z)
            viewer.key_release(z)
            expect("abx", 2, 3)
            assert viewer.panel.coords("filter-selection") == selected
            clipboard.assert_called_once_with()
            clipboard.return_value = "x\nF10"
            tap("v", 4)
            tap("Left")  # Rejection and caret movement both preserve redo.
            tap("Z", 5)
            expect("abmini", 6)
            assert clipboard.call_count == 2
            clipboard.reset_mock()
            clipboard.return_value = "mini"
            tap("a", 4)
            viewer.click(SimpleNamespace(x=210*3*scale, y=45*3*scale))
            expect("")
            tap("z", 4)
            expect("abmini", 6, 0)
            tap("d")
            tap("y", 4)  # A new change discards the old Clear operation.
            expect("d", 1)
            tap("z", 4)
            expect("abmini", 6, 0)
            tap("Return")
            expect(sent="FIND abmini\n")

            # Word navigation is local, including while the Apps frame is
            # in flight. Movement must preserve both sides of the undo stack.
            name = "..x2_-+ab9.z--"
            viewer.draw(home)
            tap("F2", 8)
            for c in name + "x":
                tap(c)
            tap("z", 4)
            history = tuple(viewer.filter_undo), tuple(viewer.filter_redo)
            tap("Left", 5)
            tap("Return")
            expect(name, 11, 14, sent="F9\n")
            viewer.draw(apps)
            expect(name, 11, 14)
            assert viewer.status.winfo_reqwidth() <= viewer.picture.width()
            tap("Left", 5)
            expect(name, 7, 14)
            tap("Right", 5)
            expect(name, 10, 14)
            tap("Right", 4)  # Collapse a selection before moving further.
            expect(name, 14)
            for i in (11, 7, 2, 0, 0):
                tap("Left", 4)
                expect(name, i)
            for i in (4, 10, 12, 14, 14):
                tap("Right", 4)
                expect(name, i)
            tap("Home")
            tap("Right", 5)
            tap("Right", 5)
            expect(name, 10, 0)
            tap("Left", 4)
            expect(name, 0)

            # Double click inside the rendered text, not an assumed host
            # font cell. Both separators and alphanumeric runs are selectable.
            left, y = viewer.panel.coords("filter-value")
            font = viewer.panel.itemcget("filter-value", "font")
            for i, start, end in ((3, 2, 4), (5, 4, 7), (8, 7, 10)):
                x = left + viewer.root.tk.call("font", "measure", font, name[:i]) + 1
                point = SimpleNamespace(x=int(x), y=int(y))
                viewer.click(point)
                viewer.double_click(point)
                expect(name, end, start)
            for x in (32, 194, 210):
                viewer.double_click(SimpleNamespace(x=x*3*scale, y=int(y)))
            for state in (1, 4, 8, 0x20000):
                viewer.double_click(SimpleNamespace(x=int(left+1), y=int(y), state=state))
            for state in (12, 13, 0x20004):
                tap("Left", state)
            viewer.inbox.put(home)
            tap("Right", 5)
            viewer.click(point)
            viewer.inbox.get_nowait()
            focus.return_value = None
            tap("Left", 4)
            viewer.double_click(SimpleNamespace(x=int(left+1), y=int(y)))
            focus.return_value = viewer.root
            viewer.busy = True
            tap("Right", 4)
            viewer.click(point)
            viewer.busy = False
            expect(name, 10, 7)
            assert history == (tuple(viewer.filter_undo), tuple(viewer.filter_redo))
            tap("y", 4)
            expect(name + "x", 15)
            tap("z", 4)
            viewer.click(point)
            viewer.double_click(point)
            tap("q")
            expect("..x2_-+q.z--", 8)
            tap("z", 4)
            expect(name, 10, 7)
            tap("End")
            # Holding the chord across a frame change cannot tile a window.
            arrow = SimpleNamespace(keysym="Left", state=5, time=87)
            viewer.key(arrow)
            viewer.key(arrow)
            expect(name, 11, 14)
            viewer.draw(panel("Folder 1/3", 0))
            viewer.key(arrow)
            viewer.key_release(arrow)
            viewer.key(arrow)
            viewer.key_release(arrow)
            expect()

        viewer.draw(panel("Apps 2/4 Recent", 0))
        for c in "foo._+-bar99":
            tap(c)
        tap("BackSpace", 4)
        expect("foo._+-", 7)
        tap("BackSpace", 4)
        expect("")
        tap("z", 4)
        tap("z", 4)
        tap("Home")
        for _ in range(3):
            tap("Right")
        tap("Delete", 4)
        expect("foo", 3)
        tap("z", 4)
        expect("foo._+-bar99", 3)
        tap("Left", 1)
        tap("Delete", 4)
        expect("fo._+-bar99", 2)
        tap("z", 4)
        expect("foo._+-bar99", 2, 3)
        for key, state in (("Y", 5), ("Z", 13), ("y", 0x20004), ("Delete", 5)):
            tap(key, state)
        viewer.inbox.put(home)
        tap("z", 4)
        viewer.inbox.get_nowait()
        focus.return_value = None
        tap("y", 4)
        focus.return_value = viewer.root
        viewer.busy = True
        tap("BackSpace", 4)
        viewer.busy = False
        expect("foo._+-bar99", 2, 3)
        viewer.focus_out(None)
        expect()

        # Replacement frames, cancellation and submitting the empty draft
        # all end the history. A released Ctrl cannot turn redo into consent.
        viewer.draw(home)
        tap("F2", 8)
        tap("x")
        viewer.draw(panel("Apps 2/3", 0))
        expect(sent="F9\n")
        tap("x")
        tap("Escape")
        expect()
        tap("z", 4)
        tap("y", 4)
        expect()
        tap("x")
        tap("z", 4)
        expect("")
        tap("Return")
        expect(sent="FIND\n")
        viewer.key(SimpleNamespace(keysym="y", state=4))
        viewer.draw(panel("Clear Recent", 0))
        tap("y")
        expect()

        viewer.draw(apps)
        tap("x")
        for _ in range(18):
            tap("a")
            tap("BackSpace")
        for _ in range(33):
            tap("z", 4)
        expect("x", 1)
        assert len(viewer.filter_redo) == 32 and not viewer.filter_undo
        viewer.draw(apps)
        expect()
        clipboard.assert_not_called()
        ask.assert_not_called()


def check_app_list_keys(viewer, legacy):
    apps = panel("Apps 2/6", 0)
    keys = {"Home": "APP FIRST", "End": "APP LAST", "Insert": "APP PIN",
            "Prior": "APP PAGEUP", "Next": "APP PAGEDOWN", "Tab": "APP FAVORITES"}
    out = StringIO()

    def press(key, state=0, stamp=0):
        viewer.key(SimpleNamespace(keysym=key, state=state, time=stamp))

    def release(key, stamp=0):
        viewer.key_release(SimpleNamespace(keysym=key, time=stamp))

    def tap(key, state=0):
        press(key, state)
        release(key)

    def expect(sent=""):
        assert out.getvalue() == sent and viewer.busy == bool(sent), out.getvalue()
        out.seek(0)
        out.truncate()

    with redirect_stdout(out), patch.object(viewer.root, "focus_displayof",
                                            return_value=viewer.root) as focus:
        viewer.draw(apps)
        assert "PgDn" in viewer.last and "Insert" in viewer.last and "Tab All/Favorites" in viewer.last
        for key, token in keys.items():
            for state in (1, 4, 8, 0x20000):
                tap(key, state)
            focus.return_value = None
            tap(key)
            focus.return_value = viewer.root
            viewer.inbox.put(apps)
            press(key)
            viewer.draw(viewer.inbox.get_nowait())
            tap(key)
            expect()
            press(key)
            expect(token+"\n")
            press("Return")  # A slow reply cannot open the new result.
            viewer.draw(apps)
            press(key)  # Windows key repeat must not undo a pin.
            tap("Return")
            release(key, 50)
            press(key, stamp=50)
            release(key, 51)
            expect()
        tap("x")
        for key in keys:
            tap(key)
        assert viewer.filter_text == "x" and viewer.panel.find_withtag("filter-caret")
        tap("Escape")
        expect()
        recent = panel("Apps 2/4 Recent", 0)
        for frame in (legacy, panel("Apps 1/2", 0, tag="W0"), panel("Apps 1/1 Recent", 0, tag="W0"),
                      panel("Confirm id", 0), panel("Output wc 1/1", 0), panel("Switcher Notes", 0)):
            viewer.draw(frame)
            assert not viewer.recent_button.winfo_manager()
            viewer.open_recent(SimpleNamespace(state=0))
            press("r", 4)
            viewer.draw(apps)
            tap("r")  # A held and rejected Ctrl+R cannot start a draft.
            assert viewer.filter_text is None
            expect()
        for frame in (apps, panel("Apps 0/0 Pinned", 0), panel("Apps 0/0 Recent", 0), recent):
            viewer.draw(frame)
            assert bool(viewer.recent_button.winfo_manager()) == (not viewer.view.recent)
            for state in (5, 12, 0x20004):
                tap("r", state)
            tap("x")
            tap("r", 4)
            viewer.open_recent(SimpleNamespace(state=0))
            assert viewer.filter_text == "x"
            tap("Escape")
            viewer.inbox.put(frame)
            tap("r", 4)
            viewer.open_recent(SimpleNamespace(state=0))
            viewer.draw(viewer.inbox.get_nowait())
            expect()
            press("r", 4)
            expect("APP RECENT\n")
            press("Return")
            viewer.draw(recent)
            tap("Return")
            tap("r")
            assert viewer.filter_text is None
            expect()
        viewer.draw(apps)
        for state in (1, 4, 8, 0x20000):
            viewer.open_recent(SimpleNamespace(state=state))
        focus.return_value = None
        tap("R", 4)
        viewer.open_recent(SimpleNamespace(state=0))
        focus.return_value = viewer.root
        expect()
        viewer.recent_button.invoke()
        expect("APP RECENT\n")
        viewer.draw(recent)
        viewer.open_recent(SimpleNamespace(state=0))  # The toolbar button has disappeared.
        expect()
        forget = panel("Clear Recent", 0)
        for frame in (apps, panel("Apps 1/2 Pinned", 0), panel("Apps 0/0 Recent", 0),
                      panel("Apps 1/2 Recent", 0, tag="W0"), panel("Confirm wc", 0)):
            viewer.draw(frame)
            tap("Delete")
            expect()
        viewer.draw(recent)
        tap("x")
        tap("Delete")
        assert viewer.filter_text == "x"
        tap("Escape")
        expect()
        for frame, key in ((recent, "Delete"), (forget, "y")):
            viewer.draw(frame)
            for state in (1, 4, 8, 0x20000):
                tap(key, state)
            focus.return_value = None
            tap(key)
            focus.return_value = viewer.root
            viewer.inbox.put(frame)
            tap(key)
            viewer.draw(viewer.inbox.get_nowait())
            expect()
        viewer.draw(recent)
        press("Delete")
        expect("APP FORGET\n")
        press("y")  # Too early. A held key must not approve on readback.
        viewer.draw(forget)
        assert not viewer.view.can_cycle and not viewer.launcher_keys
        tap("Delete")
        tap("y")
        for key in ("Return", "F10", "F9", "F11", "space", "Tab", "Insert"):
            tap(key)
        tap("r", 4)
        expect()
        press("y")
        expect("APP FORGET ALL\n")
        viewer.draw(panel("Apps 0/0 Recent", 0))
        tap("y")
        assert viewer.filter_text is None
        expect()
        for frame in (panel("Apps 1/3", 0, tag="W0"), panel("Apps 1/2 Pinned", 0, tag="W0"),
                      panel("Confirm id", 0), panel("Output id 1/2", 0),
                      panel("Apps 0/0", 0), panel("Apps 0/0 Pinned", 0)):
            viewer.draw(frame)
            for key in keys:
                if key == "Tab" and viewer.launcher_keys:
                    tap(key)  # Empty views must always offer a way back.
                    expect("APP FAVORITES\n")
                    continue
                press(key)
                viewer.draw(apps)
                tap(key)  # A rejected press stays reserved across readback.
                expect()
                viewer.draw(frame)
        ordered = panel("Apps 2/3 Pinned", 0, reorder=True)
        viewer.draw(ordered)
        tap("x")
        tap("Up", 4)
        assert viewer.filter_text == "x"
        tap("Escape")
        tap("Up", 5)
        tap("Down", 4 | 0x20000)
        focus.return_value = None
        tap("Up", 4)
        focus.return_value = viewer.root
        viewer.inbox.put(ordered)
        press("Down", 4)
        viewer.draw(viewer.inbox.get_nowait())
        tap("Down", 4)
        expect()
        press("Down")
        expect("DownArrow\n")
        viewer.draw(ordered)
        tap("Down", 4)  # The arrow was down before Ctrl.
        expect()
        tap("Down", 4)
        expect("APP PINDOWN\n")
        # Missing buttons indicate a filter or old firmware. A rejected
        # Ctrl+arrow cannot turn into a plain arrow on the next readback.
        for frame in (apps, panel("Apps 2/3 Pinned", 0), recent, panel("Confirm id", 0),
                      panel("Apps 2/3 Pinned", 0, tag="W0"), panel("Output id 1/2", 0)):
            viewer.draw(frame)
            for key in ("Up", "Down"):
                press(key, 4)
                viewer.draw(apps)
                tap(key)
                expect()
                viewer.draw(frame)
        # Home retains its workspace action outside the launcher.
        for frame in (legacy, panel("Folder 3/9", 0), panel("Notes", 1, tag="W0")):
            viewer.draw(frame)
            assert "PgDn" not in viewer.last and "Insert" not in viewer.last
            for key in ("End", "Prior", "Next", "Insert"):
                tap(key)
            expect()
            tap("Home")
            expect("Home\n")
            viewer.draw(frame)
            tap("Tab")
            expect("Tab\n")
        for scale in (1, 2):
            viewer.wide_scale = scale
            unit = 3*scale
            point = SimpleNamespace(x=160*unit, y=28*unit, state=0)
            for frame in (apps, panel("Apps 1/2 Pinned", 0, tag="W0"), panel("Confirm test", 0)):
                viewer.draw(frame)
                viewer.click(point)  # Blank Pinned count, old frame or modal.
                expect()
            pinned = panel("Apps 0/0 Pinned", 0)
            viewer.draw(pinned)
            tap("x")
            viewer.click(point)
            assert viewer.filter_text is None
            viewer.double_click(point)
            for state in (1, 4, 8, 0x20000):
                viewer.click(SimpleNamespace(x=point.x, y=point.y, state=state))
            focus.return_value = None
            viewer.click(point)
            focus.return_value = viewer.root
            viewer.inbox.put(pinned)
            viewer.click(point)
            viewer.draw(viewer.inbox.get_nowait())
            expect()
            viewer.click(point)
            expect("APP FAVORITES\n")
            viewer.draw(pinned)
            viewer.double_click(point)
            expect()


def check_apps(viewer, desktop):
    status = "UI GUI Apps 4/6 [HD]"
    confirm = "UI GUI Confirm test-app [HD]"
    assert wide_key("UI GUI System @max [HD]", 18, 6) == "F9"
    for i in range(4):
        y = 61+18*i
        assert wide_key(status, 31, y) == wide_key(status, 194, y+16) == f"PICK {i+1}"
        assert wide_key(status, 31, y+17) is None
        assert wide_key(status.replace("4/6", "6/6"), 40, y) == (f"PICK {i+1}" if i < 2 else None)
        assert wide_key(status.replace("4/6", "0/0"), 40, y) is None
    assert wide_key(status, 31, 40) == wide_key(status, 194, 55) == "F11"
    assert wide_key(status, 202, 40) == wide_key(status, 287, 55) == "FIND"
    assert wide_key(status, 235, 27) == wide_key(confirm, 48, 99) == "Escape"
    pinned = "UI GUI Apps 5/6 Pinned [HD]"
    assert wide_key(pinned, 141, 22) == wide_key(pinned, 208, 36) == "APP FAVORITES"
    assert wide_key(pinned, 141, 21) is None and wide_key(pinned, 209, 36) is None
    assert wide_key(pinned, 31, 79) == "PICK 2" and wide_key(pinned, 31, 97) is None
    pins = bytearray(28800)
    start = 65*160+116
    pins[start:start+12] = bytes.fromhex("33"*6 + "11" + "33"*5)
    assert wide_key(pinned, 202, 61, pins) == wide_key(pinned, 243, 77, pins) == "APP PINUP"
    assert wide_key(pinned, 246, 61, pins) == wide_key(pinned, 287, 77, pins) == "APP PINDOWN"
    for x, y in ((201, 68), (244, 75), (245, 69), (288, 69), (225, 60), (266, 78)):
        assert wide_key(pinned, x, y, pins) is None
    assert wide_key(pinned.replace("5/6", "1/6"), 220, 66, pins) is None
    assert wide_key(pinned.replace("5/6", "6/6"), 265, 66, pins) is None
    assert wide_key(status, 220, 66, pins) is None
    pins[start+6] = 0x33
    assert wide_key(pinned, 220, 66, pins) is None
    recent = "UI GUI Apps 0/0 Recent [HD]"
    assert wide_key(recent, 141, 22) == wide_key(recent, 208, 36) == "APP RECENT"
    assert wide_key(recent, 31, 61) is None
    populated = "UI GUI Apps 1/1 Recent [HD]"
    assert wide_key(populated, 202, 61) == wide_key(populated, 287, 77) == "APP FORGET"
    assert wide_key(populated, 229, 44) == "FIND"  # Clear filter only.
    for view in (recent, pinned, status):
        assert wide_key(view, 220, 70) is None
    forget = "UI GUI Clear Recent [HD]"
    assert wide_key(forget, 48, 99) == wide_key(forget, 131, 116) == "Escape"
    assert wide_key(forget, 201, 99) == wide_key(forget, 277, 116) == "APP FORGET ALL"
    for x, y in ((200, 99), (278, 99), (201, 98), (201, 117), (220, 70), (95, 165)):
        assert wide_key(forget, x, y) is None
    invalid = "UI GUI Confirm test-app Invalid [HD]"
    args = "UI GUI Confirm test-app Args"
    assert wide_key(confirm, 145, 104) is None
    assert wide_key(invalid, 220, 104) is None
    for frame in (invalid, args+" [HD]", args+" -f /ram/pm.conf [HD]"):
        assert wide_key(frame, 136, 99) == wide_key(frame, 196, 116) == "F11"
        for x, y in ((135, 99), (197, 99), (136, 98), (136, 117)):
            assert wide_key(frame, x, y) is None
    for bad in (" ", " a  b", " a b c d e f g h", " "+30*"a"+"x", " -u;id", " a\nb"):
        assert wide_key(args+bad+" [HD]", 220, 104) is None
    assert wide_key(args+" "+"a"*30+" [HD]", 220, 104) == "F10"
    assert wide_key(confirm, 201, 99) == wide_key(confirm, 271, 116) == "F10"
    for x, y in ((200, 99), (272, 99), (201, 98), (201, 117), (310, 165), (65, 65)):
        assert wide_key(confirm, x, y) is None
    for page in ("Apps 0/1", "Apps 5/4", "Apps 4/68", "Apps 1/9 Pinned",
                 "Apps 0/1 Pinned", "Apps 1/1 pinned", "Apps 1/9 Recent", "Apps 0/1 Recent",
                 "Apps 1/2 Pinned Recent", "Confirm ../id", "Confirm id -u"):
        assert wide_key(f"UI GUI {page} [HD]", 220, 7) is None
    original = simpledialog.askstring
    try:
        for scale in (1, 2):
            viewer.wide_scale = scale
            unit = 3*scale
            line = desktop.replace("Home Files", "Apps 4/6")
            review = desktop.replace("Home Files", "Confirm test-app")

            def point(x, y):
                return SimpleNamespace(x=x*unit, y=y*unit, x_root=viewer.panel.winfo_rootx()+x*unit,
                                       y_root=viewer.panel.winfo_rooty()+y*unit, num=0, delta=-120)

            out = StringIO()
            with redirect_stdout(out):
                viewer.draw(desktop)
                viewer.send("F10")
                viewer.send("F11")
                viewer.key(SimpleNamespace(keysym="F9"))
                viewer.draw(line)
                for invalid in (None, "bad name", "x\ny", "x"*23, "../id"):
                    simpledialog.askstring = lambda *a, **kw: invalid
                    viewer.click(point(45, 48))
                    assert not viewer.busy
                simpledialog.askstring = lambda *a, **kw: "test-app"
                viewer.send("F11")
                viewer.draw(line)
                viewer.wheel(point(120, 78))
                viewer.draw(line)
                viewer.click(point(49, 123))
                viewer.draw(review)
                viewer.double_click(point(49, 123))
                viewer.wheel(point(120, 80))
                assert not viewer.busy and not viewer.drag
                viewer.click(point(250, 105))
                viewer.click(point(250, 105))
            assert out.getvalue() == "F9\nFIND test-app\nDownArrow\nPICK 4\nF10\n"
            text = "-f /ram/pm.conf"
            editable = review.replace(" [HD]", " Args [HD]")
            edited = review.replace(" [HD]", " Args "+text+" [HD]")
            blocked = review.replace(" [HD]", " Invalid [HD]")
            out = StringIO()
            with redirect_stdout(out), patch.object(simpledialog, "askstring", return_value=text) as ask:
                viewer.draw(review)
                viewer.send("F11")
                ask.assert_not_called()
                viewer.draw(editable)
                viewer.click(point(145, 104))
                viewer.send("F10")  # Busy until the new review arrives.
                assert out.getvalue() == "ARGS "+text+"\n"
                viewer.draw(edited)
                ask.return_value = None
                viewer.send("F11")
                assert ask.call_args.kwargs["initialvalue"] == text and not viewer.busy
                for bad in ("a  b", "a b c d e f g h", "x"*31, "a\nF10", "x;y", " ", "\u00e9"):
                    ask.return_value = bad
                    viewer.click(point(150, 100))
                    viewer.draw(blocked)
                    viewer.click(point(220, 105))
                    viewer.send("F10")
                    assert not viewer.busy
                ask.return_value = ""
                viewer.key(SimpleNamespace(keysym="F11"))
                viewer.key_release(SimpleNamespace(keysym="F11"))
                viewer.draw(editable)
                viewer.click(point(230, 110))
                assert out.getvalue() == "ARGS "+text+"\n"+"ARGS ?\n"*7+"ARGS\nF10\n"

    finally:
        simpledialog.askstring = original


def check_argument_paste(viewer, desktop):
    legacy = desktop.replace("Home Files", "Confirm urlencode")
    review = legacy.replace(" [HD]", " Args [HD]")
    blocked = legacy.replace(" [HD]", " Invalid [HD]")
    text = "-f /ram/pm.conf"
    edited = text + " -u"

    def press(state=4):
        viewer.key(SimpleNamespace(keysym="v", state=state))
        viewer.key_release(SimpleNamespace(keysym="v"))

    output = StringIO()
    with redirect_stdout(output), patch.object(viewer.root, "focus_displayof", return_value=viewer.root) as focus, \
            patch.object(viewer.root, "clipboard_get", return_value=text) as clipboard, \
            patch.object(simpledialog, "askstring", return_value=None) as ask:
        for frame in (desktop, desktop.replace("Home Files", "Apps 1/3"), legacy):
            viewer.draw(frame)
            assert "Ctrl+V" not in viewer.hint.cget("text")
            press()
        viewer.draw(review)
        assert "Ctrl+V" in viewer.hint.cget("text")
        for state in (0, 5, 0x20004):
            press(state)
        focus.return_value = None
        press()
        focus.return_value = viewer.root
        viewer.inbox.put(review)
        press()
        viewer.inbox.get_nowait()
        viewer.busy = True
        press()
        viewer.busy = False
        clipboard.assert_not_called()
        clipboard.side_effect = tk.TclError("no text")
        press()
        clipboard.side_effect = None
        for bad in ("", "a\nF10", "x"*31, "x;y", "a  b", "a b c d e f g h", "\u00e9"):
            clipboard.return_value = bad
            press()
            assert not viewer.busy and "Paste rejected" in viewer.status.cget("text")
        ask.assert_not_called()
        clipboard.return_value = text
        press()
        assert ask.call_args.kwargs["initialvalue"] == text and not viewer.busy
        # Even a second identical card invalidates a dialog opened for the first.
        def stale(*args, **kwargs):
            viewer.draw(review)
            return edited

        ask.side_effect = stale
        press()
        assert not viewer.busy and not output.getvalue()
        ask.side_effect = None
        ask.return_value = edited
        viewer.draw(blocked)
        viewer.key(SimpleNamespace(keysym="v", state=4))
        viewer.send("F10")
        assert output.getvalue() == "ARGS " + edited + "\n"
        viewer.draw(review.replace(" Args ", " Args " + edited + " "))
        viewer.key(SimpleNamespace(keysym="v", state=4))
        viewer.key_release(SimpleNamespace(keysym="v"))
        assert ask.call_count == 3 and not viewer.busy
        viewer.send("F10")
        assert output.getvalue() == "ARGS " + edited + "\nF10\n"


def check_argument_recall(viewer):
    card = panel("Confirm xdump Args", 0)
    old = "-w 4 /ram/pm.conf"
    new = "-w 8 /ram/pm.conf"
    echoed = panel("Confirm xdump Args " + old, 0)
    blocked = panel("Confirm xdump Invalid", 0)
    out = StringIO()

    def tap(state=4):
        viewer.key(SimpleNamespace(keysym="Up", state=state))
        viewer.key_release(SimpleNamespace(keysym="Up"))

    def expect(sent=""):
        assert out.getvalue() == sent and viewer.busy == bool(sent), out.getvalue()
        out.seek(0)
        out.truncate()

    with redirect_stdout(out), patch.object(viewer.root, "focus_displayof", return_value=viewer.root) as focus, \
            patch.object(simpledialog, "askstring", return_value=old) as ask:
        # A card encountered on attach is not a submitted argument line.
        viewer.draw(echoed)
        tap()
        ask.assert_not_called()
        expect()
        for stale in (panel("Confirm XDUMP Args " + old, 0),
                      panel("Confirm xdump Args " + new, 0), blocked, panel("Confirm xdump", 0)):
            viewer.draw(card)
            viewer.send("F11")
            expect("ARGS " + old + "\n")
            viewer.draw(stale)
            viewer.draw(echoed)  # A late reply must not populate history.
            assert "xdump" not in viewer.argument_history

        viewer.draw(card)
        viewer.send("F11")
        expect("ARGS " + old + "\n")
        viewer.draw(echoed)
        viewer.send("F10")
        expect("F10\n")
        ask.reset_mock()
        for frame in (panel("Output xdump 1/1", 0), panel("Confirm xdump", 0),
                      panel("Confirm XDUMP Args", 0), panel("Confirm xdum Args", 0)):
            viewer.draw(frame)
            assert "Ctrl+Up" not in viewer.hint.cget("text")
            tap()
        viewer.draw(card)
        assert "Ctrl+Up" in viewer.hint.cget("text") and not viewer.view.arguments
        focus.return_value = None
        tap()
        focus.return_value = viewer.root
        tap(5)
        tap(4 | 0x20000)
        viewer.inbox.put(card)
        tap()
        viewer.draw(viewer.inbox.get_nowait())
        ask.assert_not_called()
        expect()

        # Cancel preserves the prior value. A frame arriving with the
        # dialog open prevents an edit from reaching another program.
        ask.return_value = None
        tap()
        assert ask.call_args.kwargs["initialvalue"] == old
        expect()

        def stale_edit(*args, **kwargs):
            viewer.draw(panel("Confirm hello Args", 0))
            return new

        ask.side_effect = stale_edit
        tap()
        expect()
        ask.side_effect = None
        ask.return_value = new
        viewer.draw(blocked)
        viewer.key(SimpleNamespace(keysym="Up", state=4))
        assert ask.call_args.kwargs["initialvalue"] == old
        viewer.send("F10")  # Await acknowledgement.
        expect("ARGS " + new + "\n")
        viewer.draw(panel("Confirm xdump Args " + new, 0))
        tap()  # A held Ctrl+Up does not reopen the dialog.
        assert ask.call_count == 3 and viewer.argument_history["xdump"] == new
        expect()
        viewer.draw(card)
        ask.return_value = ""
        tap()
        assert ask.call_args.kwargs["initialvalue"] == new
        expect("ARGS\n")
        viewer.draw(card)
        assert "xdump" not in viewer.argument_history

        # Bound session data and verify that confirming Clear Recent
        # forgets local argument lines, including unlaunched edits.
        ask.return_value = "-q"
        for name in "abcdefghcij":
            viewer.draw(panel("Confirm " + name + " Args", 0))
            viewer.send("F11")
            expect("ARGS -q\n")
            viewer.draw(panel("Confirm " + name + " Args -q", 0))
        assert list(viewer.argument_history) == list("defghcij")
        viewer.draw(panel("Clear Recent", 0))
        viewer.send("APP FORGET ALL")
        expect("APP FORGET ALL\n")
        assert not viewer.argument_history


def check_output(viewer, desktop):
    status = "UI GUI Output test-app 2/3 [HD]"
    assert wide_key(status, 27, 118) == wide_key(status, 77, 133) == "LeftArrow"
    assert wide_key(status, 125, 118) == wide_key(status, 175, 133) == "RightArrow"
    assert wide_key(status, 189, 118) == wide_key(status, 292, 133) == "Enter"
    assert wide_key(status, 213, 0) == wide_key(status, 261, 13) == "Escape"
    assert wide_key(status.replace("2/3", "1/3"), 37, 124) is None
    assert wide_key(status.replace("2/3", "3/3"), 150, 124) is None
    for x, y in ((77, 117), (188, 118), (293, 133), (285, 134), (255, 108), (39, 160)):
        assert wide_key(status, x, y) is None
    for bad in ("../id 1/1", "id 0/1", "id 3/2", "id 4/7", "id 1/1 @max", "bad name 1/1"):
        assert wide_key(f"UI GUI Output {bad} [HD]", 210, 123) is None
    for scale in (1, 2):
        viewer.wide_scale = scale
        unit = scale*3

        def point(x, y):
            return SimpleNamespace(x=x*unit, y=y*unit, x_root=viewer.panel.winfo_rootx()+x*unit,
                                   y_root=viewer.panel.winfo_rooty()+y*unit, num=0, delta=-120)

        line = desktop.replace("Home Files", "Output test-app 2/3")
        out = StringIO()
        with redirect_stdout(out):
            viewer.draw(line)
            viewer.key(SimpleNamespace(keysym="F10"))
            viewer.double_click(point(250, 110))
            viewer.wheel(point(28, 113))
            assert not viewer.busy and not viewer.drag
            viewer.click(point(45, 125))
            viewer.draw(line)
            viewer.wheel(point(110, 80))
            viewer.draw(line)
            viewer.click(point(236, 126))
            viewer.click(point(236, 126))
            viewer.draw(desktop)
            viewer.key(SimpleNamespace(keysym="F12"))
            viewer.draw(line)
            viewer.click(point(230, 7))
        assert out.getvalue() == "LeftArrow\nDownArrow\nEnter\nF12\nEscape\n"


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
    check_panel(viewer)
    check_compact_panel(viewer)
    check_task_clicks(viewer)
    check_task_keys(viewer, desktop, frame)
    check_task_wheel(viewer, desktop, frame)
    check_switcher(viewer, desktop)
    check_task_cycle(viewer, desktop, frame)
    check_windows(viewer, desktop, frame)
    check_maximized(viewer, desktop)
    check_snap(viewer)
    check_edge_drag(viewer)
    check_alt_drag(viewer)
    check_window_menu(viewer)
    check_placement_keys(viewer, desktop, frame)
    check_workspace_keys(viewer, desktop, frame)
    check_launcher_keys(viewer, desktop, frame)
    check_quick_search(viewer, frame)
    check_inline_filter(viewer, frame)
    check_filter_selection(viewer)
    check_filter_copy_cut(viewer, frame)
    check_filter_history(viewer)
    check_app_list_keys(viewer, frame)
    check_apps(viewer, desktop)
    check_argument_paste(viewer, desktop)
    check_argument_recall(viewer)
    check_output(viewer, desktop)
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
        viewer.key(SimpleNamespace(keysym="Tab", state=4))
        viewer.key_release(SimpleNamespace(keysym="Control_L"))
        assert not viewer.busy and not viewer.cycle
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


def dock_key(root, hardware):
    # Input is a checksum-verified board frame from desktop_dock_live.ps1.
    # Inject synthetic pointer, keyboard and focus events into a hidden viewer.
    viewer = Viewer(root, hardware)
    line = input()
    viewer.draw(line)
    if not viewer.view or not viewer.view.dock or viewer.view.page not in ("Home", "System"):
        raise SystemExit("Expected an HD kernel without a switcher on Home or System")
    # Use both Tk encodings of Alt and a held F2 after releasing Alt.
    # This frame has neither an Apps page nor a filter. A stray F2 would
    # open Notes, so reject any output before returning a key to the board.
    for alt in (8, 0x20000):
        output = StringIO()
        with redirect_stdout(output), patch.object(viewer.root, "focus_displayof", return_value=viewer.root):
            viewer.key(SimpleNamespace(keysym="F2", state=alt))
            viewer.key(SimpleNamespace(keysym="F2", state=0))
            viewer.key_release(SimpleNamespace(keysym="F2"))
        if output.getvalue() or viewer.busy or viewer.opening_search or viewer.filter_text is not None:
            raise SystemExit("Legacy frame accepted a quick search or opened Notes")
    # Exercise the active button on the actual legacy frame without
    # forwarding the probe. It must still select a task, never toggle it.
    unit = viewer.picture.width() // 320
    button = 160 if viewer.view.page == "System" else (50 if viewer.view.panel else 110)
    click = StringIO()
    with redirect_stdout(click):
        viewer.click(SimpleNamespace(x=button*unit, y=160*unit))
    if click.getvalue() != ("F3\n" if viewer.view.page == "System" else "F1\n"):
        raise SystemExit("Unexpected legacy task button action")
    viewer.draw(line)
    if viewer.view.page == "System":
        # A placement chord and its repeat after a modifier is released
        # must not send a stale command on the older board.
        for key in ("Left", "Right", "Up", "Down"):
            viewer.key(SimpleNamespace(keysym=key, state=5))
            viewer.key(SimpleNamespace(keysym=key, state=0))
            viewer.key_release(SimpleNamespace(keysym=key))
            if viewer.busy:
                raise SystemExit("Legacy firmware received a placement command")
        # This verified legacy frame must never advertise a native tile or
        # send a MOVE after a focus change. Only the task key may reach UART.
        title = SimpleNamespace(x=(viewer.view.x+60)*unit, y=(viewer.view.y+8)*unit)
        for x, y in ((160, 0), (0, 90), (319, 90)):
            edge = SimpleNamespace(x=x*unit, y=y*unit)
            viewer.click(title)
            viewer.hover(edge)
            if not viewer.drag or viewer.panel.find_withtag("drop-label"):
                raise SystemExit("Expected a floating outline on legacy firmware")
            viewer.focus_out(None)
            viewer.release(edge)
            if viewer.drag or viewer.busy or viewer.panel.find_withtag("outline"):
                raise SystemExit("Cancelled drag left a pending desktop action")
    with patch.object(root, "focus_displayof", return_value=root):
        viewer.open_window_menu(SimpleNamespace(x=60*unit, y=31*unit, state=0))
        viewer.key(SimpleNamespace(keysym="F3", state=0x20000))
        viewer.key(SimpleNamespace(keysym="F3", state=0))
        viewer.key_release(SimpleNamespace(keysym="F3"))
        if viewer.window_menu or viewer.busy:
            raise SystemExit("Legacy firmware accepted a window menu")
        # No modifier drag or fallback clicks on the old desktop.
        for x, y in ((100, 90), (button, 160)):
            viewer.click(SimpleNamespace(x=x*unit, y=y*unit, state=0x20000))
            if viewer.drag or viewer.busy:
                raise SystemExit("Legacy firmware accepted an Alt gesture")
            viewer.release(SimpleNamespace(x=0, y=90*unit))
        # No launcher support on this firmware. Even a repeat without
        # Ctrl must not open the selected item or reach the bridge.
        for key in ("space", "f"):
            viewer.key(SimpleNamespace(keysym=key, state=4))
            viewer.key(SimpleNamespace(keysym=key, state=0))
            viewer.key_release(SimpleNamespace(keysym=key))
            if viewer.busy:
                raise SystemExit("Legacy firmware received a launcher command")
        # Replay all three shortcuts against this capture, including the
        # active task. Forward the requested chord only after checking
        # that all three ways of switching agree on this exact frame.
        number = "3" if viewer.view.page == "System" else "1"
        destination = "1" if viewer.view.page == "System" else "3"
        command = None
        for digit in "123":
            shortcut = StringIO()
            with redirect_stdout(shortcut):
                viewer.key(SimpleNamespace(keysym=digit, state=4))
                viewer.draw(line)
                viewer.key(SimpleNamespace(keysym=digit, state=0))
                viewer.key_release(SimpleNamespace(keysym=digit))
            expected = click.getvalue() if digit == number else f"F{digit}\n"
            if viewer.busy or shortcut.getvalue() != expected:
                raise SystemExit(f"Unexpected legacy Ctrl+{digit} action")
            if digit == destination:
                command = shortcut.getvalue()
        viewer.key(SimpleNamespace(keysym="Control_L"))
        state = 5 if viewer.view.page == "Home" else 4
        viewer.key(SimpleNamespace(keysym="Tab", state=state))
        if viewer.busy or not viewer.panel.find_withtag("dock-tasks"):
            raise SystemExit("Task selection must remain local until release")
        keyboard = StringIO()
        with redirect_stdout(keyboard):
            viewer.key_release(SimpleNamespace(keysym="Control_L"))
            root.update_idletasks()
        # The same verified frame must produce the same single command
        # with the wheel before the harness sends it over the serial port.
        viewer.draw(line)
        mouse = StringIO()
        with redirect_stdout(mouse):
            wheel_at(viewer, 120, 160, 120 if viewer.view.page == "Home" else -120)
        if not viewer.busy or keyboard.getvalue() != mouse.getvalue():
            raise SystemExit("Task wheel disagrees with Ctrl+Tab")
        if command != keyboard.getvalue():
            raise SystemExit("Task shortcut disagrees with Ctrl+Tab")
        print(command, end="")


if __name__ == "__main__":
    if sys.argv[2:] not in ([], ["--wide"], ["--dock-key"]):
        raise SystemExit("Usage: mirror_host.py hardware [--wide|--dock-key]")
    window = tk.Tk()
    window.withdraw()
    try:
        if sys.argv[2:] == ["--dock-key"]:
            dock_key(window, sys.argv[1])
        else:
            # Only explicit, nested clipboard mocks may service a test.
            unexpected = AssertionError("Unexpected clipboard access")
            with patch.object(window, "clipboard_get", side_effect=unexpected), \
                    patch.object(window, "clipboard_clear", side_effect=unexpected), \
                    patch.object(window, "clipboard_append", side_effect=unexpected):
                run(window, sys.argv[1])
    finally:
        window.destroy()
