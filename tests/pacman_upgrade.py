# SPDX-License-Identifier: GPL-3.0-only
"""Upgrade resident packages on an emulated kernel. Use pacman_demo.py --upgrade."""
import argparse
from pathlib import Path

from boot_i386 import IMAGE, boot
from uart_elf import cases, packets, transfer


def image(name):
    return IMAGE.with_name(name + ".elf").read_bytes()


def command(text, output):
    if len(text) > 63:
        raise AssertionError(text)
    cases.append((text, output.replace("\n", "\r\n")))
    return len(cases)


def launch_favorite(greeting):
    command("gui", "UI GUI Home Files [HD]")
    command("ui apps", "UI GUI Apps 1/5 [HD]")
    favorites = command("ui favorites", "UI GUI Apps 1/2 Pinned [HD]")
    command("ui open", "UI GUI Confirm motd Args [HD]")
    output = command("ui launch", greeting + "\nExit 0\nUI GUI Output motd 1/1 [HD]")
    command("ui back", "UI GUI Home Files [HD]")
    command("ui exit", "UI Shell")
    return favorites, output


parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("kernel", nargs="?", type=Path, default=IMAGE)
parser.add_argument("--named", action="store_true", help="upgrade by name from the offline repository")
parser.add_argument("--asdeps", action="store_true", help="change motd's reason on the named upgrade")
parser.add_argument("--sysupgrade", action="store_true", help="upgrade all installed names together")
parser.add_argument("--desktop", action="store_true", help="exercise a pinned app across rollback and upgrade")
args = parser.parse_args()
if args.desktop and not args.sysupgrade:
    parser.error("use --desktop with --named --sysupgrade")
if args.sysupgrade and (not args.named or args.asdeps):
    parser.error("use --sysupgrade with --named and without --asdeps")
if args.asdeps and not args.named:
    parser.error("use --asdeps with --named")
kernel = args.kernel.read_bytes()
bootstrap = image("pacman_bootstrap")
if bootstrap.count(image("pacman")) != 1:
    raise AssertionError("Rebuild pacman_bootstrap.elf")
transfer(bootstrap, "ELF OK\r\npacman 3.5.4-1 staged in RAMFS\r\nExit 0")
archives = ["pm_motd_data", "pm_motd_gzip", "pm_data_next_gzip", "pm_app_next_gzip",
            "pm_data_conflict_gzip"]
for i, name in enumerate(archives):
    transfer(image(name), "ELF OK\r\nArchive ready\r\nExit 0", f" init 34aa000{i}")
add = "pacman -U --noconfirm /ram/t34aa000"
update_app = "pacman -S --noconfirm motd" if args.named else add + "3/a"
update_data = "pacman --sync --needed --noconfirm motd-data" if args.named else add + "2/a"
refused = ("error: motd requires motd-data=1.11-1\n"
           "error: failed to prepare transaction (could not satisfy dependencies)\nExit 1")
if args.named:
    # Start with an automatic provider. The upgrade names it directly,
    # but that must not turn it into an explicitly installed package.
    command("mkdir /ram/repo", "OK")
    command("cp /ram/t34aa0000/a /ram/repo/base.pkg.tar", "OK")
    command("cp /ram/t34aa0001/a /ram/repo/initial.pkg.tar.gz", "OK")
    command(update_app, "installed motd-data 1.10-1\ninstalled motd 1.0-1\nExit 0")
    command("rm /ram/repo/initial.pkg.tar.gz", "OK")
    command("rm /ram/repo/base.pkg.tar", "OK")
else:
    command(add + "0/a", "installed motd-data 1.10-1\nExit 0")
    command(add + "1/a", "installed motd 1.0-1\nExit 0")
reason = "motd-data\nExit 0" if args.named else "Exit 1"
command("pacman -Qdq", reason)
command("pacman -Qs MoTD DAY", "local/motd 1.0-1\n    Print the message of the day\nExit 0")
command("pacman --query --search --quiet welcome", "motd-data\nExit 0")
command("pacman -Qs PAC", "local/pacman 3.5.4-1\n    None\nExit 0")
# The same archives drive both the offline update check and explicit -U.
# A package missing from the catalog is foreign even with local dependents.
command("pacman -Qtq", "motd\npacman\nExit 0")
if not args.named:
    command("mkdir /ram/repo", "OK")
command("cp /ram/t34aa0003/a /ram/repo/app.pkg.tar.gz", "OK")
command("pacman -Qm", "motd-data 1.10-1\npacman 3.5.4-1\nExit 0")
command("pacman -Qmtq", "pacman\nExit 0")
command("cp /ram/t34aa0002/a /ram/repo/data.pkg.tar.gz", "OK")
updates = "motd 1.0-1 -> 1.1-1\nmotd-data 1.10-1 -> 1.11-1\nExit 0"
command("pacman -Qu", updates)
command("pacman --query --upgrades --quiet motd-data motd", "motd-data\nmotd\nExit 0")
command("pacman -Qutq", "motd\nExit 0")
command("pacman -Qduq", reason)
command("pacman -Qmq", "pacman\nExit 0")
command("ls /ram/db/db.lck", "Not found")
if not args.named:
    command("pacman -Up /ram/t34aa0003/a", refused)
    command("pacman --upgrade --print --print-format=%n-%v /ram/t34aa0002/a",
            "motd-data-1.11-1\nExit 0")
    command("pacman -Qu", updates)
    command("ls /ram/bin/news.txt", "Not found")
if args.asdeps:
    update_app = "pacman -S --asdeps --noconfirm motd"
command("pacman -Ssq news", "motd\nmotd-data\nExit 0")
command("pacman -Qsq news", "Exit 1")
command(update_app, refused)
command("pacman -Qsq day", "motd\nExit 0")
if args.asdeps:
    command("pacman -Qe motd", "motd 1.0-1\nExit 0")
command("pacman -Qu", updates)
command("linux /ram/bin/motd", "Welcome to XilianOS, Cyrene!\nExit 0")
command("linux /ram/bin/motd -n", "Usage: motd\nExit 2")
video = None
if args.desktop:
    from desktop_i386 import Wide
    video = Wide()
    # Deliberately move the executable ahead of Notes. Neither restoring
    # nor replacing its RAMFS object should invalidate the named pin.
    command("gui", "UI GUI Home Files [HD]")
    command("ui apps", "UI GUI Apps 1/5 [HD]")
    for label in ("Notes", "motd"):
        command("ui find " + label, "UI GUI Apps 1/1 [HD]")
        command("ui pin", "UI GUI Apps 1/1 [HD]")
    command("ui find", "UI GUI Apps 1/5 [HD]")
    command("ui next", "UI GUI Apps 2/5 [HD]")
    command("ui favorites", "UI GUI Apps 2/2 Pinned [HD]")
    moved = command("ui pinup", "UI GUI Apps 1/2 Pinned [HD]")
    command("ui exit", "UI Shell")
    before, original = launch_favorite("Welcome to XilianOS, Cyrene!")
# The shell keeps this directory busy. An rmdir failure after unlinking
# both records must restore them before a subsequent upgrade can succeed.
command("cd /ram/db/local/motd-data-1.10-1", "OK")
upgrade = "pacman -Su --noconfirm"
command(upgrade if args.sysupgrade else update_data,
        "error: failed to commit transaction (could not remove database entry)\nExit 1")
command("cd /ram", "OK")
command("ls /ram/db/db.lck", "Not found")
command("ls /ram/bin/news.txt", "Not found")
command("pacman -Qs welcome", "local/motd-data 1.10-1\n    Welcome text\nExit 0")
command("pacman -Qdq", reason)
command("pacman -Qu", updates)
command("pacman -Qql motd-data", "/ram/bin/motd.txt\nExit 0")
command("pacman -Qkk motd-data", "motd-data: 1 total file, 0 altered files\nExit 0")
command("pacman -Qo /ram/bin/motd.txt", "/ram/bin/motd.txt is owned by motd-data 1.10-1\nExit 0")
command("pacman -Qi motd-data",
        "Name           : motd-data\nVersion        : 1.10-1\n"
        "Depends On     : None\nRequired By    : motd\n\nExit 0")
command("linux /ram/bin/motd", "Welcome to XilianOS, Cyrene!\nExit 0")
if args.sysupgrade:
    if args.desktop:
        restored, replay = launch_favorite("Welcome to XilianOS, Cyrene!")
    # The consumer was already removed when its provider failed. Verify
    # both the restored executable and the local database before retrying.
    command("pacman -Qkk motd", "motd: 1 total file, 0 altered files\nExit 0")
    command("pacman -Qsq day", "motd\nExit 0")
    command("write /ram/db/db.lck held", "OK")
    command("pacman -Sup", "/ram/repo/data.pkg.tar.gz\n/ram/repo/app.pkg.tar.gz\nExit 0")
    command("pacman --sync --sysupgrade --print --print-format=%n-%v",
            "motd-data-1.11-1\nmotd-1.1-1\nExit 0")
    command("cat /ram/db/db.lck", "held")
    command("rm /ram/db/db.lck", "OK")
    command(upgrade, "upgraded motd-data 1.11-1\nupgraded motd 1.1-1\nExit 0")
    command("pacman -Sup", "Exit 0")
    command(upgrade, " there is nothing to do\nExit 0")
else:
    command(update_data, "upgraded motd-data 1.11-1\nExit 0")
    command("pacman -Qu", "motd 1.0-1 -> 1.1-1\nExit 0")
    command("pacman -Qu motd-data", "Exit 1")
    command("pacman -Qs news", "local/motd-data 1.11-1\n    Welcome text and news\nExit 0")
    command("linux /ram/bin/motd", "Welcome back to XilianOS, Cyrene!\nExit 0")
    if not args.named:
        command("pacman -Up /ram/t34aa0003/a", "/ram/t34aa0003/a\nExit 0")
        command("linux /ram/bin/motd -n", "Usage: motd\nExit 2")
    command(update_app, "upgraded motd 1.1-1\nExit 0")
command("pacman -Qu", "Exit 1")
if args.asdeps:
    command("pacman -Qd", "motd 1.1-1\nmotd-data 1.11-1\nExit 0")
    command("pacman -Qdt", "motd 1.1-1\nExit 0")
    command("pacman -Qe motd motd-data", "Exit 1")
else:
    command("pacman -Qd", "motd-data 1.11-1\nExit 0" if args.named else "Exit 1")
command("pacman -Qm motd motd-data", "Exit 1")
if args.named:
    command(update_app, "error: already installed: motd\nExit 1")
    command(update_data, "warning: motd-data-1.11-1 is up to date -- skipping\n"
            " there is nothing to do\nExit 0")
    command("ls /ram/db/db.lck", "Not found")
if not args.named:
    command("pacman -Up /ram/t34aa0004/a", refused)
command(add + "4/a", refused)
command(add + "1/a", "error: '/ram/t34aa0001/a': duplicate target\nExit 1")
command("pacman -Q", "motd 1.1-1\nmotd-data 1.11-1\npacman 3.5.4-1\nExit 0")
command("pacman -Qk motd-data", "motd-data: 2 total files, 0 missing files\nExit 0")
command("pacman -Qkk motd-data", "motd-data: 2 total files, 0 altered files\nExit 0")
command("pacman -Qqkk", "Exit 0")
command("pacman -T motd=1.1 motd-data=1.11-1", "Exit 0")
command("pacman -Qo /ram/bin/motd.txt /ram/bin/news.txt",
        "/ram/bin/motd.txt is owned by motd-data 1.11-1\n"
        "/ram/bin/news.txt is owned by motd-data 1.11-1\nExit 0")
command("pacman -Qi motd motd-data",
        "Name           : motd\nVersion        : 1.1-1\n"
        "Depends On     : motd-data=1.11-1\nRequired By    : None\n\n"
        "Name           : motd-data\nVersion        : 1.11-1\n"
        "Depends On     : None\nRequired By    : motd\n\nExit 0")
command("linux /ram/bin/motd -n", "The news file was installed by motd-data 1.11-1.\nExit 0")
command("ls /ram/db/local/motd-1.0-1", "Not found")
command("ls /ram/db/local/motd-data-1.10-1", "Not found")
command("ls /ram/db/db.lck", "Not found")
command("pacman -Qsq day", "Exit 1")
command("pacman -Qs news", "local/motd 1.1-1\n    Read the welcome text or news\n"
        "local/motd-data 1.11-1\n    Welcome text and news\nExit 0")
if args.desktop:
    updated, result = launch_favorite("Welcome back to XilianOS, Cyrene!")
command("pacman -R --noconfirm motd", "removed motd 1.1-1\nExit 0")
if args.desktop:
    # Removal must prune the one obsolete entry from both lists.
    command("gui", "UI GUI Home Files [HD]")
    command("ui apps", "UI GUI Apps 1/4 [HD]")
    command("ui favorites", "UI GUI Apps 1/1 Pinned [HD]")
    command("ui recent", "UI GUI Apps 0/0 Recent [HD]")
    command("ui exit", "UI Shell")
command("pacman -Qtq", "motd-data\npacman\nExit 0")
command("pacman -Qdtq", reason)
command("rm /ram/repo/data.pkg.tar.gz", "OK")
command("rm /ram/repo/app.pkg.tar.gz", "OK")
command("rmdir /ram/repo", "OK")
command("pacman -R --noconfirm motd-data", "removed motd-data 1.11-1\nExit 0")
command("pacman -Qsq news", "Exit 1")
command("pacman -Q", "pacman 3.5.4-1\nExit 0")
for i, name in enumerate(archives):
    transfer(image(name), "ELF OK\r\nFixture removed\r\nExit 0", f" clean 34aa000{i}")
command("ls /ram/bin/news.txt", "Not found")
command("ls /ram/bin/motd", "Not found")
command("ls /ram/bin/motd.txt", "Not found")
command("ls /ram/bin/.pm-mode", "Not found")
boot(kernel, tuple(cases), packets, video=video)
if video:
    pins = [video.frames[i][0] for i in (moved, before, restored, updated)]
    outputs = [video.frames[i][0] for i in (original, replay, result)]
    if not all(pins) or len(set(pins)) != 1:
        raise AssertionError("Pinned selection changed during upgrade")
    if not all(outputs) or outputs[0] != outputs[1] or outputs[1] == outputs[2]:
        raise AssertionError("Expected original, restored, then updated application output")
    print("XILIANOS PACMAN PINNED SYSUPGRADE PASS")

# Replay the documented two-inbox walkthrough in a separate RAMFS.
cases.clear()
packets.clear()
transfer(bootstrap, "ELF OK\r\npacman 3.5.4-1 staged in RAMFS\r\nExit 0")
transfer(image("pm_motd_data"), "ELF OK\r\nSaved /ram/local.pkg.tar\r\nExit 0", " put")
transfer(image("pm_data_next_gzip"), "ELF OK\r\nSaved /ram/local.pkg.tar.gz\r\nExit 0", " put")
command("pacman -U --noconfirm /ram/local.pkg.tar", "installed motd-data 1.10-1\nExit 0")
command("pacman -Q motd-data", "motd-data 1.10-1\nExit 0")
command("pacman -Ql motd-data", "motd-data /ram/bin/motd.txt\nExit 0")
command("pacman -U --noconfirm /ram/local.pkg.tar.gz", "upgraded motd-data 1.11-1\nExit 0")
command("pacman -Q motd-data", "motd-data 1.11-1\nExit 0")
command("pacman -Ql motd-data", "motd-data /ram/bin/motd.txt\nmotd-data /ram/bin/news.txt\nExit 0")
command("pacman -Qk motd-data", "motd-data: 2 total files, 0 missing files\nExit 0")
command("cat /ram/bin/news.txt", "The news file was installed by motd-data 1.11-1.")
command("pacman -R --noconfirm motd-data", "removed motd-data 1.11-1\nExit 0")
boot(kernel, tuple(cases), packets)
if args.asdeps:
    print("XILIANOS PACMAN UPGRADE OVERRIDE PASS")
print("XILIANOS PACMAN INSTALLED SEARCH PASS")
print("XILIANOS PACMAN UPGRADE REASON PASS")
if args.sysupgrade:
    print("XILIANOS PACMAN SYSUPGRADE PASS")
elif args.named:
    print("XILIANOS PACMAN NAMED UPGRADE PASS")
else:
    print("XILIANOS PACMAN UPGRADE PRINT PASS")
    print("XILIANOS PACMAN UPGRADE PASS")
