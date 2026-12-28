# SPDX-License-Identifier: GPL-3.0-only
"""Exercise the reviewed xaur repository on a built XilianOS kernel."""
import argparse
from dataclasses import replace
from hashlib import sha256
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT / "build"
sys.path.insert(0, str(ROOT / "scripts"))
import aur_repo
import xaur


def validate(recipes):
    entries = aur_repo.packages(recipes)
    guest = (BUILD / "pm_aur.elf").read_bytes()
    print("pm_aur.elf SHA256", sha256(guest).hexdigest())
    bundle = b"".join(archive for _, archive, _, _ in entries)
    if guest.count(bundle) != 1 or guest.count(sha256(bundle).hexdigest().encode()) != 1:
        raise AssertionError("Missing, stale or reordered repository")
    for name, archive, _, _ in entries:
        if guest.count(archive) != 1:
            raise AssertionError(f"Expected one archive for {name}")
        print(name, len(archive), "SHA256", sha256(archive).hexdigest())
    return guest


def negative(recipes):
    first = recipes[0]
    for bad in [[], [first, first], [first] * 9, [replace(first, name="../bad")],
                [replace(first, version="../../1-1")], [replace(first, programs=("other",))]]:
        try:
            aur_repo.packages(bad)
        except ValueError:
            continue
        raise AssertionError(f"Accepted invalid recipes: {bad}")
    with TemporaryDirectory(dir=BUILD) as temp, patch.object(aur_repo, "BUILD", Path(temp)):
        elf = f"makepkg_{first.name}.elf"
        for filename in (elf, first.filename):
            (Path(temp) / filename).write_bytes((BUILD / filename).read_bytes())
        for filename in (elf, first.filename):
            target = Path(temp) / filename
            original = target.read_bytes()
            target.write_bytes(original[:-1] + bytes([original[-1] ^ 1]))
            try:
                aur_repo.packages([first])
            except ValueError:
                target.write_bytes(original)
            else:
                raise AssertionError(f"Accepted altered input: {filename}")
        with patch.object(aur_repo, "MAX_TOTAL", len((Path(temp) / first.filename).read_bytes())-1):
            try:
                aur_repo.packages([first])
            except ValueError:
                return
            raise AssertionError("Accepted oversized bundle")


TRIO = ["hello", "urlencode", "xdump"]
QUARTET = ["grepcidr", *TRIO]
QUINTET = ["ddate", *QUARTET]
SEXTET = ["ddate", "grepcidr", "hello", "minised", "urlencode", "xdump"]
SEPTET = sorted([*SEXTET, "hexd"])
OCTET = ["csvquote-git", *SEPTET]
TEXT_PORTS = sorted([p for p in OCTET if p != "ddate"] + ["qprint"])
FIELD_PORTS = sorted([p for p in OCTET if p != "ddate"] + ["fex"])
VERSIONS = {"bgrep": "1.0-1", "fex": "2.0.0-1", "csvquote": "0.r52.baf37fa-1",
            "ddate": "0.2.2-3", "grepcidr": "2.0-1", "hello": "2.12.3-1",
            "hexd": "1.1.0-1", "minised": "1.16-2", "qprint": "1.1-1",
            "urlencode": "1.6.0-1", "xdump": "1.0.0-1"}


def exercise_bundle(kernel, guest, desktop, preview, ports, inbox=None):
    """Use at most five -S or -R targets to fit the eight-word launch ABI."""
    from boot_i386 import boot
    from uart_elf import cases, packets, transfer

    def command(line, reply):
        if len(line) > 63 or (line.startswith("pacman ") and len(line.split()) > 8):
            raise AssertionError(f"Long command: {line}")
        cases.append((line, reply.replace("\n", "\r\n")))
        return len(cases)

    def expect(prefix, selected, suffix=""):
        return "".join(f"{prefix} {name} {VERSIONS[name]}{suffix}\n" for name in selected) + "Exit 0"

    bootstrap = (BUILD / "pacman_bootstrap.elf").read_bytes()
    if bootstrap.count((BUILD / "pacman.elf").read_bytes()) != 1:
        raise AssertionError("Stale pacman bootstrap")
    transfer(bootstrap, "ELF OK\r\npacman 3.5.4-1 staged in RAMFS\r\nExit 0")
    transfer(guest, "ELF OK\r\nRepository ready\r\nExit 0", " sync")
    command("pacman -Sl", expect("offline", ports))
    split = 4 if len(ports) == 8 else 3
    groups = [ports[:split], ports[split:]] if len(ports) > 5 else [ports]
    for group in groups:
        command("pacman -S --noconfirm " + " ".join(group), expect("installed", group))
    catalog = ports
    for name, carrier in (inbox or {}).items():
        # Each additional package is a local transaction. No repository
        # slot is evicted, and pacman -Sl must still show the same catalog.
        transfer(carrier, "ELF OK\r\nSaved /ram/local.pkg.tar\r\nExit 0", " put")
        command("pacman -U --noconfirm /ram/local.pkg.tar", expect("installed", [name]))
        command("rm /ram/local.pkg.tar", "OK")
        command("pacman -Sl", expect("offline", catalog, " [installed]"))
        groups.append([name])
        ports = [*ports, name]
    # Keep the six-target integrity check. Larger sets need multiple calls.
    for group in (groups if len(ports) > 6 else [ports]):
        command("pacman -Qkk " + " ".join(group), "".join(
            f"{n}: 1 total file, 0 altered files\n" for n in group) + "Exit 0")
    # Eleven programs, pacman and the eight archives occupy 62 RAMFS nodes.
    # Keep /ram/ip and rotate one other input while every program is installed.
    rotate = len(ports) == 11

    def rotate_input(old, text, new, value):
        if rotate:
            command("ui exit", "UI Shell")
            command(f"cat /ram/{old}", text)
            command(f"rm /ram/{old}", "OK")
            command(f"write /ram/{new} {value}", "OK")
            command("gui", "UI GUI Home Files [HD]")

    if "csvquote" in ports:
        command("write /ram/csv 1,Qa,bQ", "OK")
        command("linux /ram/bin/csvquote -q Q /ram/csv", "1,Qa\x1fbQ\nExit 0")
        command("cat /ram/csv", "1,Qa,bQ")
    if "fex" in ports:
        command("write /ram/fields red:green:blue", "OK")
        command("linux /ram/bin/fex -f /ram/fields :2", "green\nExit 0")
        command("linux /ram/bin/fex -f /ram/fields :{1,-1}", "red:blue\nExit 0")
        # Keep room for transaction locks. The desktop can reuse /ram/ip.
        command("cat /ram/fields", "red:green:blue")
        command("rm /ram/fields", "OK")
    if "qprint" in ports:
        command("write /ram/qp X=69lian=21", "OK")
        command("linux /ram/bin/qprint -d /ram/qp", "Xilian!\nExit 0")
        command("linux /ram/bin/qprint -e /ram/qp", "X=3D69lian=3D21=\nExit 0")
        if rotate:
            command("cat /ram/qp", "X=69lian=21")
            command("rm /ram/qp", "OK")
    if "ddate" in ports:
        command("linux /ram/bin/ddate 29 2 2024", "St. Tib's Day, 3190 YOLD\nExit 0")
    if "hexd" in ports:
        dump = "    0000  58 4f 53 21  XOS!\nExit 0"
        command("write /ram/hex XOS!", "OK")
        command("linux /ram/bin/hexd -p -w4 /ram/hex", dump)
        command("cat /ram/hex", "XOS!")
        if rotate:
            command("rm /ram/hex", "OK")
    if "minised" in ports:
        command("write /ram/msg red-red", "OK")
        command("linux /ram/bin/minised s/red/blue/g /ram/msg", "blue-blue\nExit 0")
        command("cat /ram/msg", "red-red")
        if rotate:
            command("rm /ram/msg", "OK")
    command("write /ram/ip 192.0.2.7", "OK")
    command("linux /ram/bin/grepcidr -c 192.0.2.8 /ram/ip", "0\nExit 1")
    if "bgrep" in ports:
        command("linux /ram/bin/bgrep -c 2e /ram/ip", "3\nExit 0")
        command("linux /ram/bin/bgrep -c 00 /ram/ip", "0\nExit 1")
    video = None
    if desktop:
        from desktop_i386 import Wide
        video = Wide()
        command("gui", "UI GUI Home Files [HD]")
        if "csvquote" in ports:
            # Check the binary separator over UART above. Use printable output
            # for the launcher so the frame also verifies the argument text.
            command("ui apps", f"UI GUI Apps 1/{len(ports)+4} [HD]")
            command("ui find csvquote", "UI GUI Apps 1/1 [HD]")
            command("ui open", "UI GUI Confirm csvquote Args [HD]")
            csv_review = command("ui args -u /ram/csv", "UI GUI Confirm csvquote Args -u /ram/csv [HD]")
            csv_out = command("ui launch", "1,Qa,bQ\nExit 0\nUI GUI Output csvquote 1/1 [HD]")
            command("ui back", "UI GUI Home Files [HD]")
        if "fex" in ports:
            command("ui apps", f"UI GUI Apps 1/{len(ports)+4} [HD]")
            command("ui find fex", "UI GUI Apps 1/1 [HD]")
            command("ui open", "UI GUI Confirm fex Args [HD]")
            # The launcher accepts dots but rejects colon selectors.
            command("ui args -f /ram/ip :2", "UI GUI Confirm fex Invalid [HD]")
            fx_review = command("ui args -f /ram/ip .2", "UI GUI Confirm fex Args -f /ram/ip .2 [HD]")
            fx_out = command("ui launch", "0\nExit 0\nUI GUI Output fex 1/1 [HD]")
            command("ui back", "UI GUI Home Files [HD]")
        if "qprint" in ports:
            rotate_input("csv", "1,Qa,bQ", "qp", "X=69lian=21")
            command("ui apps", f"UI GUI Apps 1/{len(ports)+4} [HD]")
            command("ui find qprint", "UI GUI Apps 1/1 [HD]")
            command("ui open", "UI GUI Confirm qprint Args [HD]")
            qp_review = command("ui args -d /ram/qp", "UI GUI Confirm qprint Args -d /ram/qp [HD]")
            qp_out = command("ui launch", "Xilian!\nExit 0\nUI GUI Output qprint 1/1 [HD]")
            command("ui back", "UI GUI Home Files [HD]")
        if "ddate" in ports:
            command("ui apps", f"UI GUI Apps 1/{len(ports)+4} [HD]")
            command("ui find ddate", "UI GUI Apps 1/1 [HD]")
            command("ui open", "UI GUI Confirm ddate Args [HD]")
            date_review = command("ui args 1 1 2026", "UI GUI Confirm ddate Args 1 1 2026 [HD]")
            date_out = command("ui launch", "Sweetmorn, Chaos 1, 3192 YOLD\nExit 0\nUI GUI Output ddate 1/1 [HD]")
            command("ui back", "UI GUI Home Files [HD]")
        rotate_input("qp", "X=69lian=21", "hex", "XOS!")
        command("ui apps", f"UI GUI Apps 1/{len(ports)+4} [HD]")
        if "hexd" in ports:
            command("ui find hexd", "UI GUI Apps 1/1 [HD]")
            command("ui open", "UI GUI Confirm hexd Args [HD]")
            hex_review = command("ui args -p -w4 /ram/hex", "UI GUI Confirm hexd Args -p -w4 /ram/hex [HD]")
            hex_out = command("ui launch", dump + "\nUI GUI Output hexd 1/1 [HD]")
            command("ui back", "UI GUI Home Files [HD]")
            rotate_input("hex", "XOS!", "msg", "red-red")
            command("ui apps", f"UI GUI Apps 1/{len(ports)+4} [HD]")
        if "minised" in ports:
            command("ui find minised", "UI GUI Apps 1/1 [HD]")
            command("ui open", "UI GUI Confirm minised Args [HD]")
            edit = command("ui args s/red/blue/g /ram/msg", "UI GUI Confirm minised Args s/red/blue/g /ram/msg [HD]")
            edited = command("ui launch", "blue-blue\nExit 0\nUI GUI Output minised 1/1 [HD]")
            command("ui back", "UI GUI Home Files [HD]")
            command("ui apps", f"UI GUI Apps 1/{len(ports)+4} [HD]")
        if "bgrep" in ports:
            grep_list = command("ui find grep", "UI GUI Apps 1/2 [HD]")
            command("ui find bgrep", "UI GUI Apps 1/1 [HD]")
            command("ui open", "UI GUI Confirm bgrep Args [HD]")
            bg_review = command("ui args -c 2e /ram/ip", "UI GUI Confirm bgrep Args -c 2e /ram/ip [HD]")
            bg_out = command("ui launch", "3\nExit 0\nUI GUI Output bgrep 1/1 [HD]")
            command("ui back", "UI GUI Home Files [HD]")
            command("ui apps", f"UI GUI Apps 1/{len(ports)+4} [HD]")
            command("ui find grepcidr", "UI GUI Apps 1/1 [HD]")
        else:
            command("ui find grep", "UI GUI Apps 1/1 [HD]")
        command("ui open", "UI GUI Confirm grepcidr Args [HD]")
        review = command("ui args -c 192.0.2.7 /ram/ip",
                         "UI GUI Confirm grepcidr Args -c 192.0.2.7 /ram/ip [HD]")
        result = command("ui launch", "1\nExit 0\nUI GUI Output grepcidr 1/1 [HD]")
        command("ui back", "UI GUI Home Files [HD]")
        command("ui exit", "UI Shell")
    if "fex" in ports or "bgrep" in ports:
        command("cat /ram/ip", "192.0.2.7")
    if "bgrep" in ports:
        command("rm /ram/ip", "OK")
    if rotate and desktop:
        command("cat /ram/msg", "red-red")
        command("rm /ram/msg", "OK")
    if "qprint" in ports and not rotate:
        command("cat /ram/qp", "X=69lian=21")
        command("rm /ram/qp", "OK")
    if "csvquote" in ports and not (rotate and desktop):
        command("cat /ram/csv", "1,Qa,bQ")
        command("rm /ram/csv", "OK")
    if "hexd" in ports and not rotate:
        command("cat /ram/hex", "XOS!")
        command("rm /ram/hex", "OK")
    for group in groups:
        command("pacman -R --noconfirm " + " ".join(group), expect("removed", group))
    command("pacman -Q", "pacman 3.5.4-1\nExit 0")
    for name in ports:
        command("ls /ram/bin/" + name, "Not found")
    image = kernel.read_bytes()
    print(kernel.name, "SHA256", sha256(image).hexdigest())
    boot(image, tuple(cases), packets, video=video)
    if video:
        if video.frames[review][0] == video.frames[result][0]:
            raise AssertionError("Expected distinct review and output frames")
        if "bgrep" in ports and len({video.frames[i][0] for i in (grep_list, bg_review, bg_out)}) != 3:
            raise AssertionError("Expected distinct bgrep search, review and output frames")
        if "csvquote" in ports and video.frames[csv_review][0] == video.frames[csv_out][0]:
            raise AssertionError("Expected distinct csvquote review and output frames")
        if "fex" in ports and video.frames[fx_review][0] == video.frames[fx_out][0]:
            raise AssertionError("Expected distinct fex review and output frames")
        if "qprint" in ports and video.frames[qp_review][0] == video.frames[qp_out][0]:
            raise AssertionError("Expected distinct qprint review and output frames")
        if "hexd" in ports and video.frames[hex_review][0] == video.frames[hex_out][0]:
            raise AssertionError("Expected distinct hexd review and output frames")
        if preview:
            from desktop_i386 import save_frames
            items = [(tag, tag + ".png", video.frames[i][0]) for tag, i in (
                ("grepcidr-review", review), ("grepcidr-output", result))]
            if "bgrep" in ports:
                items.extend((tag, tag + ".png", video.frames[i][0]) for tag, i in (
                    ("grep-list", grep_list), ("bgrep-review", bg_review), ("bgrep-output", bg_out)))
            if "csvquote" in ports:
                items.extend((tag, tag + ".png", video.frames[i][0]) for tag, i in (
                    ("csvquote-review", csv_review), ("csvquote-output", csv_out)))
            if "fex" in ports:
                items.extend((tag, tag + ".png", video.frames[i][0]) for tag, i in (
                    ("fex-review", fx_review), ("fex-output", fx_out)))
            if "qprint" in ports:
                items.extend((tag, tag + ".png", video.frames[i][0]) for tag, i in (
                    ("qprint-review", qp_review), ("qprint-output", qp_out)))
            if "hexd" in ports:
                items.extend((tag, tag + ".png", video.frames[i][0]) for tag, i in (
                    ("hexd-review", hex_review), ("hexd-output", hex_out)))
            if "minised" in ports:
                items.extend((tag, tag + ".png", video.frames[i][0]) for tag, i in (
                    ("minised-review", edit), ("minised-output", edited)))
            if "ddate" in ports:
                items.extend((tag, tag + ".png", video.frames[i][0]) for tag, i in (
                    ("ddate-review", date_review), ("ddate-output", date_out)))
            save_frames(items, preview, hd={item[1] for item in items})
            save_frames(items, preview)
    size = {4: "FOUR", 5: "FIVE", 6: "SIX", 7: "SEVEN", 8: "EIGHT", 9: "NINE",
            10: "TEN", 11: "ELEVEN"}[len(ports)]
    print(f"XILIANOS {size} AUR PORTS PASS")


def exercise(kernel, guest, desktop=False, preview=None):
    from boot_i386 import boot
    from makepkg_i386 import DUMP
    from uart_elf import cases, packets, transfer

    def command(line, reply):
        if len(line) > 63:
            raise AssertionError(f"Long command: {line}")
        cases.append((line, reply.replace("\n", "\r\n")))
        return len(cases)

    def courier(words, reply="Repository refused", status=1):
        transfer(guest, f"ELF OK\r\n{reply}\r\nExit {status}", " " + words)

    def client(words, reply):
        if len("linux :uart " + words) > 63 or len(words.split()) > 7:
            raise AssertionError(f"Long client command: {words}")
        transfer(pm, "ELF OK\r\n" + reply.replace("\n", "\r\n") + "\r\nExit 0", " " + words)

    bootstrap = (BUILD / "pacman_bootstrap.elf").read_bytes()
    pm = (BUILD / "pacman.elf").read_bytes()
    if bootstrap.count(pm) != 1:
        raise AssertionError("Stale pacman bootstrap")
    # RAMFS has 64 nodes including its root. With eight slots, all five
    # fixture directories and three archives fit but the marker does not.
    # With three slots, sync runs out of space at the third archive.
    for i in range(55):
        command(f"mkdir /ram/d{i}", "OK")
    courier("init 99ab0112")
    command("ls /ram/t99ab0112", "Not found")
    for i in range(55, 60):
        command(f"mkdir /ram/d{i}", "OK")
    courier("sync")
    command("ls /ram/repo", "Not found")
    for i in range(60, 63):
        command(f"mkdir /ram/d{i}", "OK")
    for i in range(63):
        command(f"rmdir /ram/d{i}", "OK")
    command("ls /ram", "(empty)")

    transfer(bootstrap, "ELF OK\r\npacman 3.5.4-1 staged in RAMFS\r\nExit 0")
    token = "38e1b706"
    base = "/ram/t" + token
    listing = "offline hello 2.12.3-1\noffline urlencode 1.6.0-1\noffline xdump 1.0.0-1"
    courier("init abcdefg0")
    courier("init " + token, "Repository ready", 0)
    courier("init " + token)
    courier("check " + token)
    client(f"-Sl -r {base}", listing)
    command(f"pacman -Sp -r {base} hello urlencode xdump",
            f"{base}/repo/hello.pkg.tar\n{base}/repo/urlencode.pkg.tar\n"
            f"{base}/repo/xdump.pkg.tar\nExit 0")
    client(f"-Sr{base} --noconfirm hello urlencode xdump",
           "installed hello 2.12.3-1\ninstalled urlencode 1.6.0-1\ninstalled xdump 1.0.0-1")
    courier("clean " + token)
    courier("check " + token, "Payload verified", 0)
    client(f"-Qkk -r {base}", "hello: 1 total file, 0 altered files\n"
           "urlencode: 1 total file, 0 altered files\nxdump: 1 total file, 0 altered files")
    command(f"linux {base}/bin/hello -g XilianOS", "XilianOS\nExit 0")
    command(f"linux {base}/bin/urlencode -f /ram/pm.conf", "%5boptions%5d%0a\nExit 0")
    cases.append((f"linux {base}/bin/xdump -w 4 /ram/pm.conf", DUMP))
    client(f"-Rr{base} --noconfirm hello urlencode xdump",
           "removed hello 2.12.3-1\nremoved urlencode 1.6.0-1\nremoved xdump 1.0.0-1")
    command(f"write {base}/repo/keep ok", "OK")
    courier("clean " + token)
    command(f"cat {base}/repo/keep", "ok")
    command(f"rm {base}/repo/keep", "OK")
    # Corrupt only the last archive. Cleanup must leave the first in place.
    damaged = f"{base}/repo/xdump.pkg.tar"
    command(f"cp {damaged} /ram/backup", "OK")
    command(f"write {damaged} edited", "OK")
    courier("clean " + token)
    command(f"cat {damaged}", "edited")
    command(f"rm {damaged}", "OK")
    command(f"cp /ram/backup {damaged}", "OK")
    command("rm /ram/backup", "OK")
    command(f"pacman -Sl -r {base}", listing + "\nExit 0")
    courier("clean " + token, "Repository removed", 0)
    command(f"ls {base}", "Not found")
    # The last archive collides. Roll back only our two exclusive creations.
    command("mkdir /ram/repo", "OK")
    command("write /ram/repo/xdump.pkg.tar keep", "OK")
    courier("sync")
    command("ls /ram/repo/hello.pkg.tar", "Not found")
    command("ls /ram/repo/urlencode.pkg.tar", "Not found")
    command("cat /ram/repo/xdump.pkg.tar", "keep")
    command("rm /ram/repo/xdump.pkg.tar", "OK")
    command("rmdir /ram/repo", "OK")
    courier("sync", "Repository ready", 0)
    courier("sync")
    command("pacman -Sl", listing + "\nExit 0")
    command("pacman -Q", "pacman 3.5.4-1\nExit 0")
    video = None
    if desktop:
        from desktop_i386 import Wide
        video = Wide()
        command("pacman -S --noconfirm hello urlencode xdump",
                "installed hello 2.12.3-1\ninstalled urlencode 1.6.0-1\ninstalled xdump 1.0.0-1\nExit 0")
        command("gui", "UI GUI Home Files [HD]")
        command("ui apps", "UI GUI Apps 1/7 [HD]")
        command("ui find url", "UI GUI Apps 1/1 [HD]")
        empty = command("ui open", "UI GUI Confirm urlencode Args [HD]")
        filled = command("ui args -f /ram/pm.conf", "UI GUI Confirm urlencode Args -f /ram/pm.conf [HD]")
        invalid = command("ui args -d | cat", "UI GUI Confirm urlencode Invalid [HD]")
        blocked = command("ui launch", "UI GUI Confirm urlencode Invalid [HD]")
        cleared = command("ui args", "UI GUI Confirm urlencode Args [HD]")
        command("ui args -f /ram/pm.conf", "UI GUI Confirm urlencode Args -f /ram/pm.conf [HD]")
        result = command("ui launch", "%5boptions%5d%0a\nExit 0\nUI GUI Output urlencode 1/1 [HD]")
        command("ui back", "UI GUI Home Files [HD]")
        command("ui apps", "UI GUI Apps 1/7 [HD]")
        command("ui recent", "UI GUI Apps 1/1 Recent [HD]")
        reopened = command("ui open", "UI GUI Confirm urlencode Args [HD]")
        command("ui back", "UI GUI Apps 1/1 Recent [HD]")
        command("ui back", "UI GUI Home Files [HD]")
        command("ui exit", "UI Shell")
        command("pacman -R --noconfirm hello urlencode xdump",
                "removed hello 2.12.3-1\nremoved urlencode 1.6.0-1\nremoved xdump 1.0.0-1\nExit 0")
    image = kernel.read_bytes()
    print(kernel.name, "SHA256", sha256(image).hexdigest())
    boot(image, tuple(cases), packets, video=video)
    if video:
        frames = [frame[0] for frame in video.frames]
        if len({frames[i] for i in (empty, filled, invalid, result)}) != 4:
            raise AssertionError("Expected four distinct launcher frames")
        if frames[invalid] != frames[blocked] or frames[empty] != frames[cleared]:
            raise AssertionError("Invalid or cleared arguments changed the wrong view")
        # The background list may differ on reopening from Recent.
        def field(i):
            return b"".join(frames[i][y*160+24:y*160+136] for y in range(68, 91))
        if field(reopened) != field(empty) or field(filled) == field(empty):
            raise AssertionError("Arguments missing or retained across launches")
        if preview:
            from desktop_i386 import save_frames
            items = [(tag, tag + ".png", frames[i]) for tag, i in (
                ("review", empty), ("arguments", filled), ("invalid", invalid), ("output", result))]
            save_frames(items, preview, hd={item[1] for item in items})
            save_frames(items, preview)
        print("XILIANOS AUR DESKTOP ARGUMENTS PASS")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("kernel", nargs="?", type=Path, default=BUILD / "XilianOS.bin")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check-only", action="store_true")
    mode.add_argument("--desktop", action="store_true")
    parser.add_argument("--preview", type=Path, metavar="XILIAN32")
    parser.add_argument("--inbox", choices=["qprint", "fex", "bgrep"], nargs="+",
                        help="install separate archives alongside the original eight")
    parser.add_argument("--ports", nargs="+", choices=xaur.PORTS, default=TRIO)
    args = parser.parse_args()
    if args.preview and not args.desktop:
        parser.error("Use --preview with --desktop")
    if not args.check_only and args.ports not in (TRIO, QUARTET, QUINTET, SEXTET, SEPTET, OCTET, TEXT_PORTS, FIELD_PORTS):
        parser.error("Expected a sorted trio, quartet, quintet, sextet, septet or a documented eight-port set")
    inbox = None
    if args.inbox:
        if args.ports != OCTET or len(set(args.inbox)) != len(args.inbox):
            parser.error("--inbox needs distinct extras and the original eight-port catalog")
        from makepkg_i386 import check_package
        inbox = {name: check_package(name) for name in args.inbox}
    selected = [xaur.PORTS[name].recipe for name in args.ports]
    carrier = validate(selected)
    if not args.check_only:
        negative(selected)
        if args.ports == TRIO:
            exercise(args.kernel, carrier, args.desktop, args.preview)
        else:
            # AUR package bases may differ from the names installed by pacman.
            exercise_bundle(args.kernel, carrier, args.desktop, args.preview, [p.name for p in selected], inbox)
    print("XILIANOS AUR REPOSITORY PASS")
