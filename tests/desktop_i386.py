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


def save_frames(items, hardware, hd=()):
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
        for name, filename, pixels in items:
            path = directory / filename
            photo = tk.PhotoImage(master=window, data=scan.render("W", pixels), format="PPM")
            if filename in hd:
                # The USB mirror expands 3x. HDMI uses 6x nearest-neighbor.
                photo = photo.zoom(2, 2)
                if (photo.width(), photo.height()) != (1920, 1080):
                    raise AssertionError(f"Unexpected output size for {filename}")
            photo.write(str(path), format="png")
            print(name, "preview", path)
    finally:
        window.destroy()
    return directory


def save_previews(switcher, files, split, apps, review, output, ranked, favorites, pinned, recent, clear,
                  home, desktop, hardware):
    hd = ("cyrene-home-hd.png", "cyrene-desktop-hd.png")
    return save_frames([("Task switcher", "task-switcher.png", switcher),
                        ("Maximized Files", "maximized-files.png", files),
                        ("Snapped windows", "snapped-windows.png", split),
                        ("Applications", "applications.png", apps),
                        ("Confirm launch", "confirm-launch.png", review),
                        ("Program output", "program-output.png", output),
                        ("Launcher ranking", "launcher-ranking.png", ranked),
                        ("Launcher favorites", "launcher-favorites.png", favorites),
                        ("Favorites view", "launcher-pinned.png", pinned),
                        ("Recent apps", "launcher-recent.png", recent),
                        ("Clear recent", "launcher-recent-clear.png", clear),
                        ("Home", hd[0], home), ("Show desktop", hd[1], desktop)], hardware, hd)


def check_viewer_frames(hardware, cases, frames, transitions, scrolls, clicks, drags, menus, focus,
                        legacy_panel):
    # Replay the checked i386 responses and the packed frame read at each
    # prompt. No synthetic panel bytes or hard-coded window positions.
    from base64 import b64encode
    from contextlib import redirect_stdout
    from io import StringIO
    from types import SimpleNamespace
    import tkinter as tk
    sys.path.insert(0, str(IMAGE.parents[1] / "scripts"))
    from mirror import Viewer
    from mirror_host import wheel_at
    from unittest.mock import patch

    keys = {"ui maximize": "F6", "ui snap left": "F7", "ui snap right": "F8"}
    window = tk.Tk()
    window.withdraw()
    try:
        viewer = Viewer(window, hardware)
        viewer.wide_scale = 1

        def draw(index):
            data = b64encode(frames[index][0]).decode("ascii")
            viewer.draw(f"W {data} {cases[index-1][1]}")

        def check_task_chord(index, symbol, expected, state=4):
            draw(index)
            event = SimpleNamespace(keysym=symbol, state=state)
            output = StringIO()
            with patch.object(window, "focus_displayof", return_value=window), redirect_stdout(output):
                viewer.key(event)
                if not viewer.busy:
                    raise AssertionError(f"No shortcut for {symbol} at prompt {index}")
                draw(index + 1)
                viewer.key(SimpleNamespace(keysym=symbol, state=0))
                viewer.key_release(event)
            if output.getvalue() != expected + "\n" or viewer.busy or not viewer.view:
                raise AssertionError((index, symbol, expected, output.getvalue()))

        # Replay only transitions exercised by the i386 launcher. A held
        # Space must never become Open when the Apps frame arrives.
        launcher_actions = 0
        filter_actions = 0
        for index, (line, status) in enumerate(cases):
            if line != "ui apps" and line.split()[:2] != ["ui", "find"]:
                continue
            if not (status.startswith("UI GUI Apps ") or
                    cases[index-1][1].startswith("UI GUI Apps ")):
                continue  # Modal rejection probes, not launcher transitions.
            draw(index)
            search = line != "ui apps"
            symbol = "f" if search else "space"
            event = SimpleNamespace(keysym=symbol, state=4)
            query = line.removeprefix("ui find").strip() if search else ""
            expected = ("FIND " + query).rstrip() if search else "F9"
            output = StringIO()
            with patch.object(window, "focus_displayof", return_value=window), \
                    patch("mirror.simpledialog.askstring", return_value=query) as dialog, \
                    redirect_stdout(output):
                viewer.key(event)
                if not viewer.busy:
                    raise AssertionError(f"No shortcut at prompt {index} for {line}")
                draw(index + 1)
                viewer.key(SimpleNamespace(keysym=symbol, state=0))
                viewer.key_release(event)
            if dialog.call_count != int(search) or output.getvalue() != expected + "\n" or viewer.busy:
                raise AssertionError((index, line, dialog.call_count, output.getvalue()))
            launcher_actions += 1
            if not search:
                continue

            # Replay the same query by typing over the actual Apps plane.
            # An empty submission must clear the guest filter. Holding
            # Return across the reply must not open the new selection.
            draw(index)
            output = StringIO()
            with patch.object(window, "focus_displayof", return_value=window), \
                    patch("mirror.simpledialog.askstring") as dialog, redirect_stdout(output):
                for char in query or "x":
                    key = SimpleNamespace(keysym=char, char=char, state=int(char.isupper()))
                    viewer.key(key)
                    viewer.key_release(key)
                if not query:
                    erase = SimpleNamespace(keysym="BackSpace", char="\b", state=0)
                    viewer.key(erase)
                    viewer.key_release(erase)
                if (viewer.filter_text != query or not viewer.panel.find_withtag("filter-caret")
                        or output.getvalue() or viewer.busy):
                    raise AssertionError((index, query, viewer.filter_text, output.getvalue()))
                enter = SimpleNamespace(keysym="Return", char="\r", state=0)
                viewer.key(enter)
                if not viewer.busy or viewer.filter_text is not None or viewer.panel.find_withtag("app-filter"):
                    raise AssertionError(f"Unfinished launcher edit at prompt {index}")
                draw(index+1)
                viewer.key(enter)
                viewer.key_release(enter)
            if dialog.called or viewer.busy or output.getvalue() != expected + "\n":
                raise AssertionError((index, query, output.getvalue()))
            filter_actions += 1

        # Replay Alt+F2 from the actual desktop or split window preceding
        # a launcher search. Type the first letter before the Apps reply.
        quick_queries = []
        for index, (line, status) in enumerate(cases):
            if not line.startswith("ui find ") or cases[index-1][0] != "ui apps":
                continue
            draw(index-1)
            query = line.removeprefix("ui find ")
            chord = SimpleNamespace(keysym="F2", state=0x20000)
            enter = SimpleNamespace(keysym="Return", state=0, char="\r")
            output = StringIO()
            with patch.object(window, "focus_displayof", return_value=window), \
                    patch("mirror.simpledialog.askstring") as dialog, redirect_stdout(output):
                viewer.key(chord)
                for i, char in enumerate(query):
                    event = SimpleNamespace(keysym=char, char=char, state=int(char.isupper()))
                    viewer.key(event)
                    viewer.key_release(event)
                    if i == 0:
                        if not viewer.busy or viewer.filter_text != char:
                            raise AssertionError((index, "opening search", viewer.filter_text))
                        draw(index)
                        viewer.key(SimpleNamespace(keysym="F2", state=0))
                        viewer.key_release(chord)
                if viewer.filter_text != query or viewer.busy:
                    raise AssertionError((index, query, viewer.filter_text))
                viewer.key(enter)
                draw(index+1)
                viewer.key(enter)
                viewer.key_release(enter)
            if dialog.called or viewer.busy or output.getvalue() != f"F9\nFIND {query}\n":
                raise AssertionError((index, query, output.getvalue()))
            quick_queries.append(query)
        if quick_queries != ["fil", "TeS", "ID", "wc", "echo"]:
            raise AssertionError(quick_queries)
        print("XILIANOS I386 QUICK SEARCH REPLAY PASS")

        # Match each scoped viewer token to a real guest navigation command.
        # Hold over readback to ensure a pin isn't undone or a page skipped.
        list_keys = {"ui first": "Home", "ui last": "End", "ui pageup": "Prior",
                     "ui pagedown": "Next", "ui pin": "Insert", "ui favorites": "Tab", "ui recent": "r"}
        replayed = set()
        views = set()
        recent_clicks = [0, 0]
        for index, (line, status) in enumerate(cases):
            if line not in list_keys or not status.startswith("UI GUI Apps "):
                continue
            draw(index)
            event = SimpleNamespace(keysym=list_keys[line], state=4 if line == "ui recent" else 0)
            output = StringIO()
            empty = cases[index-1][1].startswith("UI GUI Apps 0/0 ")
            expected = "APP " + line[3:].upper() + "\n"
            if empty and line not in ("ui favorites", "ui recent"):
                expected = ""
            with patch.object(window, "focus_displayof", return_value=window), redirect_stdout(output):
                viewer.key(event)
                if viewer.busy != bool(expected):
                    raise AssertionError((index, line, viewer.busy))
                draw(index + 1)
                event.state = 0  # The modifier can be released before the key.
                viewer.key(event)
                viewer.key_release(event)
            if output.getvalue() != expected or viewer.busy or viewer.filter_text is not None:
                raise AssertionError((index, line, output.getvalue()))
            if expected:
                replayed.add(line)
            if line == "ui favorites":
                # Replay both the gold Pinned label and the Tab All button
                # from real guest pixels. A blank header has no click target.
                draw(index)
                if not viewer.view.favorites_button:
                    continue
                unit = viewer.picture.width() // 320
                point = SimpleNamespace(x=170*unit, y=29*unit)
                output = StringIO()
                with patch.object(window, "focus_displayof", return_value=window), redirect_stdout(output):
                    viewer.click(point)
                    if not viewer.busy:
                        raise AssertionError(f"No Favorites click at prompt {index}")
                    draw(index+1)
                    viewer.double_click(point)
                if output.getvalue() != expected or viewer.busy:
                    raise AssertionError((index, line, output.getvalue()))
                views.add(" Pinned " in status)
            if line == "ui recent":
                draw(index)
                back = " Recent " in cases[index-1][1]
                if bool(viewer.recent_button.winfo_manager()) == back:
                    raise AssertionError(f"Unexpected Recent toolbar state at {index}")
                unit = viewer.picture.width() // 320
                point = SimpleNamespace(x=170*unit, y=29*unit)
                output = StringIO()
                with patch.object(window, "focus_displayof", return_value=window), redirect_stdout(output):
                    if back:
                        viewer.click(point)
                    else:
                        viewer.recent_button.invoke()
                    if not viewer.busy:
                        raise AssertionError(f"No Recent toggle at prompt {index}")
                    draw(index+1)
                    if back:
                        viewer.double_click(point)
                    else:
                        viewer.recent_button.invoke()  # A stale toolbar click cannot toggle back.
                if output.getvalue() != expected or viewer.busy:
                    raise AssertionError((index, line, output.getvalue()))
                recent_clicks[back] += 1
        if replayed != set(list_keys):
            raise AssertionError(f"Missing launcher shortcut replay: {set(list_keys) - replayed}")
        if views != {False, True}:
            raise AssertionError("Missing All/Favorites click direction")
        if not all(recent_clicks):
            raise AssertionError("Missing Recent toolbar or return button")

        # Replay both moves against real guest planes. A filtered Favorites
        # list can report the same index and count as an unfiltered one.
        moved = []
        for index, (line, status) in enumerate(cases):
            if line not in ("ui pinup", "ui pindown"):
                continue
            up = line == "ui pinup"
            changed = cases[index-1][1] != status
            expected = "APP " + line[3:].upper() + "\n" if changed else ""
            for mouse in (False, True):
                draw(index)
                unit = viewer.picture.width() // 320
                event = SimpleNamespace(keysym="Up" if up else "Down", state=0 if mouse else 4,
                                        x=(220 if up else 266)*unit, y=70*unit)
                output = StringIO()
                with patch.object(window, "focus_displayof", return_value=window), redirect_stdout(output):
                    if mouse:
                        viewer.click(event)
                    else:
                        viewer.key(event)
                    if viewer.busy != changed:
                        raise AssertionError((index, line, mouse))
                    draw(index+1)
                    if mouse:
                        viewer.double_click(event)
                    else:
                        event.state = 0
                        viewer.key(event)
                        viewer.key_release(event)
                if output.getvalue() != expected or viewer.busy:
                    raise AssertionError((index, line, mouse, output.getvalue()))
            if changed:
                moved.append(line)
        if moved != ["ui pinup", "ui pindown"]:
            raise AssertionError(moved)
        print("XILIANOS I386 FAVORITES ORDER REPLAY PASS")

        # Use the real Recent list and modal planes in both directions.
        # A key repeat or double-click must not accept a dialog, start a
        # search after clearing, or select the row behind Cancel.
        clear_actions = {
            "ui forget": ("Delete", "APP FORGET", 242, 66),
            "ui back": ("Escape", "Escape", 89, 106),
            "ui forget all": ("y", "APP FORGET ALL", 236, 106),
        }
        checked = []
        for index, (line, status) in enumerate(cases):
            if line not in clear_actions:
                continue
            before = cases[index-1][1] == "UI GUI Clear Recent [HD]"
            if before == (status == "UI GUI Clear Recent [HD]"):
                continue
            symbol, token, x, y = clear_actions[line]
            for mouse in (False, True):
                draw(index)
                unit = viewer.picture.width() // 320
                event = SimpleNamespace(keysym=symbol, x=x*unit, y=y*unit, state=0)
                output = StringIO()
                with patch.object(window, "focus_displayof", return_value=window), redirect_stdout(output):
                    if mouse:
                        viewer.click(event)
                    else:
                        viewer.key(event)
                    if not viewer.busy:
                        raise AssertionError((index, line, mouse))
                    draw(index+1)
                    if mouse:
                        viewer.double_click(event)
                    else:
                        viewer.key(event)
                        viewer.key_release(event)
                if output.getvalue() != token+"\n" or viewer.busy or viewer.filter_text is not None:
                    raise AssertionError((index, line, mouse, output.getvalue()))
            checked.append(line)
        if checked != ["ui forget", "ui back", "ui forget", "ui forget all"]:
            raise AssertionError(checked)
        print("XILIANOS I386 CLEAR RECENT REPLAY PASS")

        # Press over the window body, then release Alt before the button.
        # A delayed second press must neither select a row nor undo the drop.
        edges = {"F6": (160, 0), "F7": (0, 90), "F8": (319, 90)}
        for index in drags:
            draw(index)
            command = cases[index][0]
            unit = viewer.picture.width() // 320
            start = SimpleNamespace(x=(viewer.view.x+60)*unit, y=(viewer.view.y+26)*unit,
                                    state=0x20000)
            if command.startswith("ui move "):
                x, y = map(int, command.split()[2:])
                expected = f"MOVE {x} {y}"
                x, y = x+60, y+26
            else:
                expected = keys[command]
                x, y = edges[expected]
            end = SimpleNamespace(x=x*unit, y=y*unit, state=0)
            output = StringIO()
            with patch.object(window, "focus_displayof", return_value=window), redirect_stdout(output):
                viewer.click(start)
                if viewer.drag != (60, 26):
                    raise AssertionError((index, viewer.drag))
                viewer.hover(end)
                if viewer.drop_key != (expected if expected in edges else "") or output.getvalue():
                    raise AssertionError((index, viewer.drop_key, output.getvalue()))
                viewer.release(end)
                if not viewer.busy or viewer.drag or viewer.panel.find_withtag("outline"):
                    raise AssertionError(f"Invalid Alt drop at prompt {index}")
                draw(index + 1)
                viewer.double_click(end)
            if output.getvalue() != expected + "\n" or viewer.busy:
                raise AssertionError((index, command, output.getvalue()))

        # Verify the menu against the guest's actual window state. Neither
        # opening nor hovering should send anything down the serial line.
        for index, row, label in menus:
            draw(index)
            line = cases[index][0]
            target = "F4" if line == "ui desktop" else keys[line]
            unit = viewer.picture.width() // 320
            title = SimpleNamespace(x=(viewer.view.x+40)*unit, y=(viewer.view.y+8)*unit, state=0)
            output = StringIO()
            with patch.object(window, "focus_displayof", return_value=window), redirect_stdout(output):
                if label in ("Restore", "Untile"):
                    hotkey = SimpleNamespace(keysym="F3", state=0x20000)
                    viewer.key(hotkey)
                    viewer.key_release(hotkey)
                else:
                    viewer.open_window_menu(title)
                menu = viewer.window_menu
                if not menu or menu.actions[row] != (label, target):
                    raise AssertionError((index, line, menu and menu.actions))
                point = SimpleNamespace(x=(menu.x+10)*unit, y=(menu.y+7+14*row)*unit, state=0)
                viewer.hover(point)
                if menu.selected != row or output.getvalue() or not viewer.panel.find_withtag("window-menu"):
                    raise AssertionError((index, menu.selected, output.getvalue()))
                viewer.click(point)
                if not viewer.busy or viewer.window_menu or viewer.panel.find_withtag("window-menu"):
                    raise AssertionError(f"Unfinished menu action at prompt {index}")
                draw(index+1)
                viewer.double_click(point)
            if output.getvalue() != target + "\n" or viewer.busy:
                raise AssertionError((index, line, target, output.getvalue()))

        for index, arrow in transitions:
            draw(index)
            if not viewer.view or not viewer.view.can_place:
                raise AssertionError(f"Missing placement controls at prompt {index}")
            expected = keys[cases[index][0]]
            event = SimpleNamespace(keysym=arrow, state=5)
            output = StringIO()
            with redirect_stdout(output):
                viewer.key(event)
                draw(index + 1)
                viewer.key(event)  # Holding Down must not restore two levels.
                viewer.key_release(event)
            if output.getvalue() != expected + "\n" or viewer.busy:
                raise AssertionError((index, arrow, expected, output.getvalue()))

        # The guest has already exercised each following command. The wheel
        # must select it from the preceding frame, even on a split desktop.
        tasks = {"ui files": "F1", "ui notes": "F2", "ui system": "F3"}
        task_x = (50, 108, 166) if legacy_panel else (19, 31, 43)
        task_y = 160 if legacy_panel else 175
        with patch.object(window, "focus_displayof", return_value=window):
            for index, delta in scrolls:
                expected = tasks[cases[index][0]]
                check_task_chord(index, expected[-1], expected)
                draw(index)
                output = StringIO()
                with redirect_stdout(output):
                    wheel_at(viewer, task_x[0], task_y, delta)
                    wheel_at(viewer, task_x[0], task_y, delta)
                    if not viewer.busy or output.getvalue() != expected + "\n":
                        raise AssertionError((index, delta, expected, output.getvalue()))
                    draw(index + 1)
                    if viewer.busy or not viewer.view:
                        raise AssertionError(f"Task selection did not resume at prompt {index+1}")

        # Focus the visible peer from metadata + pixels in each actual
        # split frame, including both directions on the two-page preview.
        for index, side in focus:
            check_task_chord(index, side, tasks[cases[index][0]], 0x20000)

        # Bind the Files shortcuts to actual guest transitions. Storage,
        # the hidden desktop and the launcher's Ctrl+R are separate modes.
        file_actions = 0
        for index, (line, status) in enumerate(cases):
            if not index or not cases[index-1][1].startswith(("UI GUI Folder ", "UI GUI Preview ")):
                continue
            if line == "ui back":
                check_task_chord(index, "Up", "Backspace", 0x20000)
            elif line == "ui refresh":
                check_task_chord(index, "r", "R")
            else:
                continue
            file_actions += 1
        if file_actions < 6:
            raise AssertionError("Expected folder and preview navigation with refresh")

        # Verify the active/hidden task stripe against actual kernel pixels.
        # A double-click after the reply must not undo the first click.
        for index, slot in clicks:
            x = task_x[slot]
            if cases[index][0] != "ui desktop":
                raise AssertionError(f"Expected a desktop toggle after prompt {index}")
            check_task_chord(index, str(slot+1), "F4")
            check_task_chord(index, "d", "F4")
            draw(index)
            unit = viewer.picture.width() // 320
            event = SimpleNamespace(x=x*unit, y=task_y*unit)
            output = StringIO()
            with redirect_stdout(output):
                viewer.click(event)
                if not viewer.busy:
                    raise AssertionError(f"No task click at prompt {index}")
                draw(index + 1)
                viewer.double_click(event)
            if output.getvalue() != "F4\n" or viewer.busy:
                raise AssertionError((index, x, output.getvalue()))
    finally:
        window.destroy()
    print(f"XILIANOS I386 INLINE FILTER REPLAY PASS ({filter_actions} transitions)")
    print("XILIANOS I386 LAUNCHER NAVIGATION REPLAY PASS")
    print("XILIANOS I386 LAUNCHER FAVORITES REPLAY PASS")
    print("XILIANOS I386 FAVORITES VIEW REPLAY PASS")
    print(f"XILIANOS I386 RECENT APPS REPLAY PASS ({sum(recent_clicks)} chords, "
          f"{recent_clicks[0]} toolbar clicks, {recent_clicks[1]} returns)")
    print(f"XILIANOS I386 LAUNCHER SHORTCUT REPLAY PASS ({launcher_actions} transitions)")
    print(f"XILIANOS I386 WINDOW MENU REPLAY PASS ({len(menus)} transitions)")
    print(f"XILIANOS I386 ALT DRAG REPLAY PASS ({len(drags)} transitions)")
    print(f"XILIANOS I386 PLACEMENT REPLAY PASS ({len(transitions)} transitions)")
    print(f"XILIANOS I386 TASK WHEEL REPLAY PASS ({len(scrolls)} transitions)")
    print(f"XILIANOS I386 WORKSPACE REPLAY PASS ({len(clicks)} toggles, {len(focus)} focus changes)")
    print(f"XILIANOS I386 FILES NAVIGATION REPLAY PASS ({file_actions} transitions)")
    print(f"XILIANOS I386 TASK CLICK REPLAY PASS ({len(clicks)} transitions)")
    print(f"XILIANOS I386 TASK SHORTCUT REPLAY PASS ({len(scrolls)+len(clicks)} transitions)")


def check_taskbar(frames, visible, home, cycle, note, hidden, legacy, legacy_icons=False):
    edge = bytes.fromhex("33"*3 + "77"*10 + "33"*147)
    y = 146 if legacy else 170
    if any(frames[i][0][y*160:(y+1)*160] != edge for i in visible):
        raise AssertionError(f"Missing panel edge at y={y}")
    # Two 134x16 menu rows and two complete task slots at two pixels per byte.
    expected = 2 * (67*16 + (28*23 if legacy else 5*9))
    if any(frames[i][1] != expected for i in cycle) or frames[cycle[-1]][0] != frames[home][0]:
        raise AssertionError("Launcher round trip did not repaint exactly two rows and two slots")
    if legacy:
        if frames[hidden][0][153*160+155] != 0xbb or frames[note][0][173*160+30] & 15 != 12:
            raise AssertionError("Missing legacy tray highlight or Files resume marker")
        return

    def row(index, y):
        return frames[index][0][y*160:(y+1)*160].hex()

    if row(hidden, 172)[309] != "b" or row(note, 172)[309] != "2":
        raise AssertionError("Wrong Show Desktop tray highlight")
    if row(note, 179)[18:20] != "cc":
        raise AssertionError("Missing Files resume marker")
    for index, mark in ((note, "bbbbbb"), (hidden, "33bb33")):
        if row(index, 178)[28:34] != "333333" or row(index, 179)[28:34] != mark:
            raise AssertionError("Wrong Notes active or hidden indicator")

    def icon(active, idle, x, y, left, top, width, height):
        # A transparent pixel follows the selection background. Comparing
        # both states also detects ink matching one of the two backgrounds.
        pixels = []
        for line in range(top, top+height):
            selected, normal = row(active, line), row(idle, line)
            for col in range(left, left+width):
                a, b = selected[col], normal[col]
                if (a, b) == ("3", "1"):
                    continue
                if a != b or not (x <= col < x+4 and y <= line < y+4):
                    raise AssertionError(f"Icon at {x},{y} leaked or changed at {col},{line}")
                pixels.append((col-x, line-y, a))
        if (len({color for _, _, color in pixels}) < 3 or
                {dx for dx, _, _ in pixels} != set(range(4)) or
                {dy for _, dy, _ in pixels} != set(range(4))):
            raise AssertionError(f"Expected a three-color or richer 4x4 icon at {x},{y}")
        return tuple(pixels)

    menus = [home, *cycle[:-1]]
    glyphs = set()
    for slot, index in enumerate(menus):
        x = 16 + slot*12
        if row(index, 179)[x:x+6] != "777777":
            raise AssertionError(f"Missing launcher highlight in slot {slot}")
        if not legacy_icons:
            # The task occupies 10x9 with the last line reserved for its
            # state. In Home, exclude the rounded edge and the label.
            y = 55 + 17*slot
            for idle in menus:
                if idle == index:
                    continue
                task = icon(index, idle, x+1, 173, x-2, 171, 10, 8)
                item = icon(index, idle, 23, y+6, 15, y, 23, 16)
                if task != item:
                    raise AssertionError(f"Home and taskbar icons differ in slot {slot}")
                glyphs.add(task)
                if row(idle, 179)[x-2:x+8] != "1"*10:
                    raise AssertionError(f"Stale indicator in slot {slot}")
            if row(index, 179)[x-2:x+8] != "3377777733":
                raise AssertionError(f"Wrong indicator width in slot {slot}")
            if any(row(i, line)[x+8:x+10] != "00" for i in menus for line in range(171, 180)):
                raise AssertionError(f"Missing two-pixel gap after slot {slot}")
            continue
        # The preceding compact panel used 6x6 icons and larger Home artwork.
        glyph = []
        for y in range(172, 178):
            line = row(index, y)
            glyph.append(line[x:x+6])
            if set(line[x-2:x] + line[x+6:x+8]) - set("013"):
                raise AssertionError(f"Icon outside slot {slot} at y={y}")
        if not set("".join(glyph)) - set("013"):
            raise AssertionError(f"Empty icon in slot {slot}")
        glyphs.add(tuple(glyph))
    if len(glyphs) != 4:
        raise AssertionError("Expected four distinct compact glyphs")
    size = 36 if legacy_icons else 24
    print(f"XILIANOS I386 COMPACT PANEL PASS ({size}x{size} icons, 60x54 targets, {expected} update bytes)")


def test(kernel, hardware=None, legacy_panel=False, legacy_devices=False, legacy_apps=False,
         legacy_icons=False):
    video = Wide()
    cases = []
    visible = {}

    def step(command, expected):
        cases.append((command, expected))
        # Snapshot zero is taken at the very first shell prompt.
        return len(cases)

    def gui(command, expected):
        if expected.startswith("Confirm ") and not legacy_apps:
            expected += " Args"
        i = step(command, "UI GUI " + expected + " [HD]")
        visible[i] = command
        return i

    def launch(name, output):
        i = step("ui launch", output + f"\r\nUI GUI Output {name} 1/1 [HD]")
        visible[i] = "ui launch"
        return i

    # Build a two-page preview in the emulated RAMFS. Lines wrap at 23 bytes.
    step("write /ram/book " + "A"*44, "OK")
    for letter in "BCD":
        step("append /ram/book " + letter*44, "OK")
    home = gui("gui", "Home Files")
    home_cycle = [gui("ui next", "Home " + name) for name in ("Notes", "System", "Shell", "Files")]
    no_window = gui("ui desktop", "Home Files")
    home_cards = gui("ui switch", "Switcher Files")
    wrap_left = gui("ui prev", "Switcher System")
    wrap_right = gui("ui next", "Switcher Files")
    cycle = gui("ui switch", "Switcher Notes")
    full_cycle = gui("gui", "Switcher Notes")
    cancel_home = gui("ui back", "Home Files")
    gui("ui files", "Volumes /ram")
    gui("ui prev", "Volumes /dev")
    devices = 2 if legacy_devices else 5
    gui("ui open", f"Folder 1/{devices}")
    folder = gui("ui next", f"Folder 2/{devices}")
    hide_folder = gui("ui desktop", "Desktop Files")
    unchanged = [gui(cmd, "Desktop Files") for cmd in
                 ("ui next", "ui row 1", "ui move 0 14", "ui refresh", "ui status")]
    show_folder = gui("ui desktop", f"Folder 2/{devices}")
    gui("ui switch", "Switcher Notes")
    cancel_folder = gui("ui back", f"Folder 2/{devices}")
    gui("ui system", "System")
    restored_folder = gui("ui files", f"Folder 2/{devices}")
    gui("ui back", "Volumes /dev")
    gui("ui next", "Volumes /ram")
    drag_folder = gui("ui open", "Folder 1/1")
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
    notes_home = gui("ui home", "Home Notes")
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
    drag_many = gui("ui open", "Folder 1/9")
    gui("ui move 61 15", "Folder 1/9 @61,15")
    gui("ui maximize", "Folder 1/9 @max")
    gui("ui open", "Folder 0/0 - Empty folder @max")
    gui("ui refresh", "Folder 0/0 - Empty folder @max")
    gui("ui back", "Folder 1/9 @max")
    gui("ui next", "Folder 2/9 @max")
    gui("ui refresh", "Folder 2/9 @max")
    max_files = gui("ui next", "Folder 3/9 @max")
    max_full = gui("gui", "Folder 3/9 @max")
    gui("ui notes", "Notes")
    notes_max = gui("ui maximize", "Notes @max")
    system = gui("ui system", "System")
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
    # Ctrl+Tab commits a named task only after the selected card arrives.
    gui("ui switch", "Switcher Notes")
    gui("ui next", "Switcher System")
    cancel_cycle = gui("ui back", "Folder 3/9 @left+Notes")
    gui("ui switch", "Switcher Notes")
    cycle_notes = gui("ui notes", "Notes @right+Files")
    gui("ui switch", "Switcher Files")
    gui("ui prev", "Switcher System")
    gui("ui next", "Switcher Files")
    cycle_files = gui("ui files", "Folder 3/9 @left+Notes")
    unfiltered = gui("ui apps", "Apps 1/3")
    gui("ui recent", "Apps 0/0 Recent")
    no_recent = gui("ui recent", "Apps 1/3")
    gui("ui find fil", "Apps 1/1")
    toggle_closed = gui("ui apps", "Folder 3/9 @left+Notes")
    unfiltered_again = gui("ui apps", "Apps 1/3")
    gui("ui find fil", "Apps 1/1")
    from_launcher = gui("ui open", "Folder 3/9 @left+Notes")
    gui("ui apps", "Apps 1/3")
    gui("ui find TeS", "Apps 1/1")
    gui("ui pick 1", "Notes @right+Files")
    gui("ui files", "Folder 3/9 @left+Notes")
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
    # The guest installs i386 ELF fixtures into its own volatile /ram/bin.
    # A regular file without the owner execute bit must never be offered.
    for name in ("uname", "echo", "id"):
        step("xpm -S " + name, "Installed /ram/bin/" + name)
    step("write /ram/bin/plain text", "OK")
    gui("gui", "Home Files")
    gui("ui apps", "Apps 1/6")
    tail = gui("ui prev", "Apps 6/6")
    gui("ui pick 3", "Apps 6/6")
    gui("ui next", "Apps 1/6")
    gui("ui find plain", "Apps 0/0")
    gui("ui open", "Apps 0/0")
    jumps = ("ui first", "ui last", "ui pageup", "ui pagedown")
    stationary = [gui(s, "Apps 0/0") for s in (*jumps, "ui pin")]
    catalog = gui("ui find", "Apps 1/6")
    gui("ui pagedown", "Apps 5/6")
    jump_tail = gui("ui last", "Apps 6/6")
    empty_favorites = gui("ui favorites", "Apps 0/0 Pinned")
    stationary += [gui(s, "Apps 0/0 Pinned") for s in ("ui open", "ui pick 1", "ui pin", *jumps)]
    return_tail = gui("ui favorites", "Apps 6/6")
    # Pin uname from the last page. An explicit Open must still review
    # the same executable. Searching E gives the prefix echo priority.
    gui("ui pin", "Apps 1/6")
    gui("ui open", "Confirm uname")
    gui("ui back", "Apps 1/6")
    gui("ui find E", "Apps 1/5")
    gui("ui open", "Confirm echo")
    gui("ui back", "Apps 1/5")
    gui("ui next", "Apps 2/5")
    gui("ui next", "Apps 3/5")
    gui("ui pin", "Apps 3/5")  # Notes stays third while filtered.
    gui("ui find", "Apps 1/6")
    favorites = gui("ui next", "Apps 2/6")
    pinned_view = gui("ui favorites", "Apps 2/2 Pinned")
    stationary += [gui("ui launch", "Apps 2/2 Pinned")]
    gui("ui open", "Confirm uname")
    stationary += [gui("ui favorites", "Confirm uname"), gui("ui recent", "Confirm uname")]
    pinned_back = gui("ui back", "Apps 2/2 Pinned")
    pinned_refresh = gui("ui refresh", "Apps 2/2 Pinned")
    stationary += [gui("ui pindown", "Apps 2/2 Pinned")]
    moved_up = gui("ui pinup", "Apps 1/2 Pinned")
    stationary += [gui("ui pinup", "Apps 1/2 Pinned")]
    moved_all = gui("ui favorites", "Apps 1/6")
    step("ui exit", "UI Shell")
    gui("gui", "Home Files")
    moved_reopened = gui("ui apps", "Apps 1/6")
    gui("ui favorites", "Apps 1/2 Pinned")
    gui("ui open", "Confirm uname")
    gui("ui back", "Apps 1/2 Pinned")
    moved_back = gui("ui pindown", "Apps 2/2 Pinned")
    no_match = gui("ui find id", "Apps 0/0 Pinned")
    stationary += [gui("ui open", "Apps 0/0 Pinned")]
    gui("ui favorites", "Apps 1/1")
    no_match_again = gui("ui favorites", "Apps 0/0 Pinned")
    gui("ui find E", "Apps 1/2 Pinned")
    stationary += [gui("ui pindown", "Apps 1/2 Pinned")]
    gui("ui next", "Apps 2/2 Pinned")
    gui("ui favorites", "Apps 5/5")
    gui("ui open", "Confirm uname")
    gui("ui back", "Apps 5/5")
    gui("ui favorites", "Apps 2/2 Pinned")
    gui("ui find", "Apps 1/2 Pinned")
    gui("ui next", "Apps 2/2 Pinned")
    restored_all = gui("ui favorites", "Apps 2/6")
    step("ui exit", "UI Shell")
    gui("gui", "Home Files")
    gui("ui apps", "Apps 1/6")
    favorites_again = gui("ui next", "Apps 2/6")
    gui("ui open", "Confirm uname")
    gui("ui back", "Apps 2/6")
    gui("ui pin", "Apps 6/6")
    gui("ui first", "Apps 1/6")
    unpinned = gui("ui pin", "Apps 2/6")
    gui("ui pin", "Apps 1/6")
    gui("ui favorites", "Apps 1/1 Pinned")
    empty_after_unpin = gui("ui pin", "Apps 0/0 Pinned")
    return_unpinned = gui("ui favorites", "Apps 2/6")
    gui("ui favorites", "Apps 0/0 Pinned")
    gui("ui back", "Home Files")
    reopened_apps = gui("ui apps", "Apps 1/6")
    gui("ui last", "Apps 6/6")
    stationary += [gui(s, "Apps 6/6") for s in ("ui last", "ui pagedown")]
    jump_two = gui("ui pageup", "Apps 2/6")
    clamp_top = gui("ui pageup", "Apps 1/6")
    stationary += [gui(s, "Apps 1/6") for s in ("ui first", "ui pageup")]
    # The prefix echo must outrank Files, Notes and System even though
    # RAMFS is scanned after the desktop apps. uname stays on page two.
    ranked = gui("ui find E", "Apps 1/5")
    gui("ui open", "Confirm echo")
    gui("ui back", "Apps 1/5")
    ranked_tail = gui("ui prev", "Apps 5/5")
    gui("ui pick 1", "Confirm uname")
    gui("ui back", "Apps 5/5")
    ranked_top = gui("ui first", "Apps 1/5")
    gui("ui next", "Apps 2/5")
    clamp_end = gui("ui pagedown", "Apps 5/5")
    refreshed = gui("ui refresh", "Apps 1/5")
    cleared = gui("ui find", "Apps 1/6")
    row_two = gui("ui next", "Apps 2/6")
    gui("ui next", "Apps 3/6")
    apps = gui("ui next", "Apps 4/6")
    review = gui("ui pick 4", "Confirm id")
    reject_run = [gui(s, "Confirm id") for s in
                  ("ui open", "ui pick 4", "ui launch id", "ui  launch", "ui find uname",
                   "ui move 8 18", "ui row 1", "ui next", "ui note Overwritten", "ui pin", *jumps)]
    cancel_run = gui("ui back", "Apps 4/6")
    no_launch = gui("ui launch", "Apps 4/6")
    close_apps = gui("ui back", "Home Files")
    gui("ui launch", "Home Files")
    gui("ui apps", "Apps 1/6")
    gui("ui find ID", "Apps 1/1")
    stationary += [gui(s, "Apps 1/1") for s in jumps]
    selected = gui("ui open", "Confirm id")
    output = launch("id", "uid=1000 gid=1000\r\nExit 0")
    stale_output = [gui(cmd, "Output id 1/1") for cmd in
                    ("ui launch", "ui apps", "ui output", "ui pick 4", "ui prev", "ui next",
                     "ui switch", "ui desktop", "ui note Overwritten", "ui find uname",
                     "ui pin", "ui favorites", "ui recent", *jumps)]
    after_output = gui("ui open", "Home Files")
    reopen = gui("ui output", "Output id 1/1")
    gui("ui back", "Home Files")
    step("ui exit", "UI Shell")
    step("get", "Review the board notes.Confirm the boot path.")
    step("xpm -S wc", "Installed /ram/bin/wc")
    gui("gui", "Home Files")
    fresh = gui("ui output", "Home Files")
    drag_volumes = gui("ui files", "Volumes /ram")
    gui("ui move 85 27", "Volumes /ram @85,27")
    gui("ui snap left", "Volumes /ram @left")
    gui("ui notes", "Notes")
    gui("ui snap right", "Notes @right+Files")
    pair = gui("ui files", "Volumes /ram @left+Notes")
    gui("ui apps", "Apps 1/7")
    gui("ui find wc", "Apps 1/1")
    gui("ui open", "Confirm wc")
    error = launch("wc", "Usage: wc [-l|-w|-c] FILE\r\nExit 2")
    returned = gui("ui back", "Volumes /ram @left+Notes")
    last_error = gui("ui output", "Output wc 1/1")
    again = gui("ui open", "Volumes /ram @left+Notes")
    gui("ui snap left", "Volumes /ram @85,27")
    step("ui exit", "UI Shell")
    # The executable bit survives truncation. A real loader rejection must
    # not become a recent launch. wc ran and returned 2, so it does count.
    step("write /ram/bin/echo bad", "OK")
    gui("gui", "Home Files")
    gui("ui apps", "Apps 1/7")
    gui("ui find echo", "Apps 1/1")
    gui("ui open", "Confirm echo")
    launch("echo", "Invalid ELF size")
    gui("ui back", "Home Files")
    gui("ui apps", "Apps 1/7")
    gui("ui recent", "Apps 4/4 Recent")
    recent = gui("ui first", "Apps 1/4 Recent")
    stationary += [gui("ui forget all", "Apps 1/4 Recent")]
    clear = gui("ui forget", "Clear Recent")
    stationary += [gui(s, "Clear Recent") for s in
                   ("ui open", "ui launch", "ui forget", "ui pick 2", "ui pin", "ui forget all x")]
    restored_history = gui("ui back", "Apps 1/4 Recent")
    gui("ui open", "Confirm wc")
    after_review = gui("ui back", "Apps 1/4 Recent")
    gui("ui next", "Apps 2/4 Recent")
    gui("ui favorites", "Apps 0/0 Pinned")
    gui("ui recent", "Apps 2/4 Recent")
    gui("ui recent", "Apps 5/7")
    gui("ui recent", "Apps 2/4 Recent")
    gui("ui find id", "Apps 1/1 Recent")
    gui("ui open", "Confirm id")
    launch("id", "uid=1000 gid=1000\r\nExit 0")
    gui("ui back", "Home Files")
    gui("ui apps", "Apps 1/7")
    gui("ui recent", "Apps 4/4 Recent")
    repeated = gui("ui first", "Apps 1/4 Recent")
    gui("ui open", "Confirm id")
    step("ui exit", "UI Shell")
    step("xpm -R id", "Removed")
    gui("gui", "Home Files")
    gui("ui apps", "Apps 1/6")
    gui("ui recent", "Apps 3/3 Recent")
    gui("ui find id", "Apps 0/0 Recent")
    stationary += [gui("ui open", "Apps 0/0 Recent")]
    gui("ui recent", "Apps 0/0")
    gui("ui recent", "Apps 0/0 Recent")
    stationary += [gui("ui forget", "Apps 0/0 Recent")]
    gui("ui find wc", "Apps 1/1 Recent")
    gui("ui pin", "Apps 1/1 Recent")
    gui("ui forget", "Clear Recent")
    empty_history = gui("ui forget all", "Apps 0/0 Recent")
    stationary += [gui("ui forget all", "Apps 0/0 Recent")]
    gui("ui find", "Apps 0/0 Recent")
    gui("ui favorites", "Apps 1/1 Pinned")
    gui("ui open", "Confirm wc")
    launch("wc", "Usage: wc [-l|-w|-c] FILE\r\nExit 2")
    gui("ui back", "Home Files")
    gui("ui apps", "Apps 1/6")
    gui("ui recent", "Apps 1/1 Recent")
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
    if any(frames[i][1] for i in [no_window, prevent_move, stale, no_launch, fresh,
                                  *unchanged, *blocked, *locked, *reject_run, *stale_output, *stationary]):
        raise AssertionError("An ignored command repainted the desktop")
    # Two distinct real programs, one writing to stderr and returning 2.
    # Their text bodies and their exit-status rows must both differ.
    for y in (46, 55):
        rows = slice(y*160, (y+7)*160)
        if frames[output][0][rows] == frames[error][0][rows]:
            raise AssertionError("Expected different output text and exit statuses")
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

    # Compare the three unselected built-in rows before and after they
    # shift down a slot. All ties must retain their original order.
    def builtins(i, top):
        return b"".join(frames[i][0][y*160+16:y*160+97] for y in range(top, top+53))

    expected = bytearray(builtins(apps, 61))
    for row, name in enumerate(("Files", "Notes", "System")):
        # Five jade pixels starting in the low nibble of an odd x.
        x = 57 + name.lower().index("e") * 6
        offset = (row*18 + 13)*81 + x//2 - 16
        if expected[offset:offset+3] != bytes([0x11]*3):
            raise AssertionError("Expected clear background before filtering")
        expected[offset:offset+3] = bytes([0x1b, 0xbb, 0xbb])
    if (frames[ranked][0][74*160+28:74*160+31] != bytes([0x3b, 0xbb, 0xbb])
            or expected != builtins(ranked, 79) or frames[ranked][0] != frames[refreshed][0]
            or frames[catalog][0] != frames[cleared][0]):
        raise AssertionError("Launcher order changed across ties, refresh or clear")
    print("XILIANOS I386 LAUNCHER RANKING PASS")
    for a, b in ((tail, jump_tail), (row_two, jump_two), (catalog, clamp_top),
                 (ranked, ranked_top), (ranked_tail, clamp_end)):
        if frames[a][0] != frames[b][0]:
            raise AssertionError(f"Launcher navigation changed results at prompts {a} and {b}")
    print("XILIANOS I386 LAUNCHER NAVIGATION PASS")
    # The five pixels across each gold star start at odd x=189. The
    # preceding pixel must retain the normal or selected row background.
    pinned = frames[favorites][0]
    if (pinned != frames[favorites_again][0] or frames[unpinned][0] != frames[row_two][0]
            or pinned[69*160+94:69*160+97] != bytes([0x1a, 0xaa, 0xaa])
            or pinned[87*160+94:87*160+97] != bytes([0x3a, 0xaa, 0xaa])):
        raise AssertionError("Lost launcher favorites, marker or selection after unpin")
    print("XILIANOS I386 LAUNCHER FAVORITES PASS")
    for a, b in ((tail, return_tail), (pinned_view, pinned_back), (pinned_view, pinned_refresh),
                 (no_match, no_match_again), (favorites, restored_all), (empty_favorites, empty_after_unpin),
                 (unpinned, return_unpinned), (catalog, reopened_apps)):
        if frames[a][0] != frames[b][0]:
            raise AssertionError(f"Favorites view changed at prompts {a} and {b}")
    only = frames[pinned_view][0]
    for y in range(61, 132):
        span = slice(y*160+16, y*160+97)
        if only[span] != (pinned[span] if y < 96 else b"\x11"*81):
            raise AssertionError(f"Favorites view retained a non-favorite or lost a row at y={y}")
    if frames[empty_favorites][0] == frames[no_match][0]:
        raise AssertionError("Missing empty favorites state")
    print("XILIANOS I386 FAVORITES VIEW PASS")
    if frames[no_recent][0] != frames[unfiltered][0] or frames[recent][0] != frames[after_review][0]:
        raise AssertionError("Recent apps changed on a view toggle or canceled review")
    def row_label(index, row):
        start = 61+row*18
        return b"".join(frames[index][0][y*160+28:y*160+94] for y in range(start+5,start+12))

    if (row_label(moved_up, 0) != row_label(pinned_view, 1)
            or row_label(moved_up, 1) != row_label(pinned_view, 0)
            or row_label(moved_all, 0) != row_label(moved_up, 0)
            or frames[moved_all][0] != frames[moved_reopened][0]
            or frames[moved_back][0] != frames[pinned_view][0]):
        raise AssertionError("Favorites lost the selected item or order during a round trip")
    print("XILIANOS I386 FAVORITES ORDER PASS")

    if (row_label(recent, 0) == row_label(repeated, 0)
            or row_label(recent, 1) == row_label(repeated, 1)
            or row_label(recent, 2) != row_label(apps, 1)
            or row_label(recent, 3) != row_label(apps, 0)
            or row_label(repeated, 0) != row_label(apps, 3)):
        raise AssertionError("Wrong MRU order after duplicate launch or rejected ELF")
    if (frames[recent][0] != frames[restored_history][0]
            or len({frames[i][0] for i in (recent, clear, empty_history)}) != 3):
        raise AssertionError("Clear Recent lost a selection or failed to show the dialog")
    print("XILIANOS I386 CLEAR RECENT PASS")
    print("XILIANOS I386 RECENT APPS PASS")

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
                 (split, toggle_closed), (unfiltered, unfiltered_again), (split, from_launcher),
                 (apps, cancel_run), (apps, no_launch),
                 (home, close_apps), (review, selected), *[(review, i) for i in reject_run],
                 (home, after_output), (output, reopen), (home, fresh), (error, last_error),
                 (pair, returned), (pair, again), *[(output, i) for i in stale_output],
                 *[(lone, i) for i in locked],
                 (split, tile_restore), (split, show_pair), (split, cancel_pair),
                 (split, cancel_cycle), (inactive, cycle_notes), (split, cycle_files),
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
    check_taskbar(frames, visible, home, home_cycle, note, hide_note, legacy_panel,
                  legacy_icons or legacy_apps or legacy_devices)
    sky = slice(14*160, (146 if legacy_panel else 170)*160)
    if (frames[hide_note][0][sky] != frames[hide_folder][0][sky] or
            frames[hide_note][0][sky] in (frames[home][0][sky], frames[note][0][sky])):
        raise AssertionError("Show Desktop retained window pixels")
    print("Home SHA256", sha256(frames[home][0]).hexdigest())
    print("Show Desktop SHA256", sha256(frames[hide_preview][0]).hexdigest())
    print("Task switcher SHA256", sha256(frames[cards][0]).hexdigest())
    print("Maximized Files SHA256", sha256(frames[max_files][0]).hexdigest())
    print("Snapped windows SHA256", sha256(frames[split][0]).hexdigest())
    print("Applications SHA256", sha256(frames[apps][0]).hexdigest())
    print("Launcher ranking SHA256", sha256(frames[ranked][0]).hexdigest())
    print("Launcher favorites SHA256", sha256(pinned).hexdigest())
    print("Favorites view SHA256", sha256(only).hexdigest())
    print("Recent apps SHA256", sha256(frames[recent][0]).hexdigest())
    print("Confirm launch SHA256", sha256(frames[review][0]).hexdigest())
    print("Program output SHA256", sha256(frames[output][0]).hexdigest())
    if hardware is not None:
        check_viewer_frames(hardware, cases, frames, [
            (stale, "Down"), (floating, "Left"), (inactive, "Left"),
            (swapped, "Right"), (refocus, "Up"), (tile_restore-1, "Down"),
            (displaced, "Right"), (normal-1, "Down"),
        ], [
            (restored-1, -120), (back, -120), (notes_home, 120),
            (max_full, -120), (notes_max, -120), (system, -120),
            (max_resumed-1, 120), (split, -120), (refocus-1, 120),
        ], [
            (folder, 0), (show_folder-1, 0), (after_show-3, 0),
            (after_show-1, 0), (restore_moved, 0), (recall_note, 1),
            (restored-2, 2), (show_pair-3, 0), (show_pair-1, 0),
        ], [
            drag_folder, drag_many, drag_volumes, second, notes_max-1, floating, displaced,
        ], [
            (second, 0, "Maximize"), (after_cancel, 0, "Restore"),
            (restore_moved, 3, "Show desktop"), (recall_note, 3, "Show desktop"),
            (floating, 1, "Tile left"), (inactive, 1, "Tile left"),
            (swapped, 2, "Tile right"), (refocus, 0, "Maximize"),
            (tile_restore-1, 0, "Restore"), (normal-1, 2, "Untile"), (again, 1, "Untile"),
        ], [
            (left-1, "Left"), (split, "Right"), (refocus-1, "Left"),
            (last, "Right"), (resumed_page-1, "Left"), (pair-1, "Left"),
        ], legacy_panel)
        save_previews(frames[cards][0], frames[max_files][0], frames[split][0],
                      frames[apps][0], frames[review][0], frames[output][0], frames[ranked][0],
                      pinned, only, frames[recent][0], frames[clear][0],
                      frames[home][0], frames[hide_preview][0], hardware)
        print("XILIANOS I386 HD PREVIEWS PASS (1920x1080)")
    print("XILIANOS I386 DESKTOP RESUME PASS")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("kernel", type=Path, nargs="?", default=IMAGE)
    parser.add_argument("--legacy-panel", action="store_true",
                        help="require the preceding fixed 34-row taskbar instead of the compact one")
    parser.add_argument("--legacy-icons", action="store_true",
                        help="require 36px compact icons (implied by --legacy-apps and --legacy-devices)")
    parser.add_argument("--legacy-apps", action="store_true",
                        help="require the older launch confirmation without argument editing")
    parser.add_argument("--legacy-devices", action="store_true",
                        help="require the earlier devfs with only fb0 and console")
    parser.add_argument("--preview", type=Path, metavar="XILIAN32",
                        help="use this hardware checkout and Tk to save desktop previews")
    args = parser.parse_args()
    test(args.kernel.read_bytes(), args.preview, args.legacy_panel, args.legacy_devices, args.legacy_apps,
         args.legacy_icons)
