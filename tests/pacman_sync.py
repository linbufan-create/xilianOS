# SPDX-License-Identifier: GPL-3.0-only
"""Run the resident offline client with real Linux i386 ELF archives in RAMFS."""
import argparse
from pathlib import Path

from boot_i386 import IMAGE, boot
from uart_elf import cases, packets, transfer


def image(name):
    return IMAGE.with_name(name + ".elf").read_bytes()


def command(line, expected):
    if len(line) > 63:
        raise AssertionError(line)
    cases.append((line, expected.replace("\n", "\r\n")))
    return len(cases)


parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("kernel", nargs="?", type=Path, default=IMAGE)
parser.add_argument("--desktop", action="store_true", help="launch the installed ELF from Apps")
parser.add_argument("--preview", type=Path, help="Xilian-32 repository for the USB palette")
args = parser.parse_args()
if args.preview and not args.desktop:
    parser.error("--preview requires --desktop")
bootstrap = image("pacman_bootstrap")
if bootstrap.count(image("pacman")) != 1:
    raise AssertionError("Rebuild pacman_bootstrap.elf")
transfer(bootstrap, "ELF OK\r\npacman 3.5.4-1 staged in RAMFS\r\nExit 0")
transfer(image("pm_motd_data"), "ELF OK\r\nSaved /ram/local.pkg.tar\r\nExit 0", " put")
transfer(image("pm_motd_gzip"), "ELF OK\r\nSaved /ram/local.pkg.tar.gz\r\nExit 0", " put")
install = "pacman -S --noconfirm motd"
command("mkdir /ram/repo", "OK")
command("cp /ram/local.pkg.tar.gz /ram/repo/app.pkg.tar.gz", "OK")
command("pacman -Sl", "offline motd 1.0-1\nExit 0")
command(install, "error: motd requires motd-data>=1.9\nExit 1")
command("ls /ram/db/db.lck", "Not found")
command("cp /ram/local.pkg.tar /ram/repo/data.pkg.tar", "OK")
command("pacman -Slq", "motd\nmotd-data\nExit 0")
command("pacman -Sl", "offline motd 1.0-1\noffline motd-data 1.10-1\nExit 0")

# 64 nodes, 14 occupied. With eight left, the lock, first package and
# second package through desc all fit. Its files record cannot be created.
for i in range(42):
    command(f"mkdir /ram/fill{i}", "OK")
command(install, "error: could not open file /ram/db/local/motd-1.0-1/files: No space left on device\n"
                 "error: failed to commit transaction (could not update database)\nExit 1")
for path in ("bin/motd", "bin/motd.txt", "db/db.lck", "db/local/motd-1.0-1", "db/local/motd-data-1.10-1"):
    command("ls /ram/" + path, "Not found")
command("pacman -Q", "pacman 3.5.4-1\nExit 0")
for i in range(42):
    command(f"rmdir /ram/fill{i}", "OK")
command(install, "installed motd-data 1.10-1\ninstalled motd 1.0-1\nExit 0")
command("pacman -Sl", "offline motd 1.0-1 [installed]\noffline motd-data 1.10-1 [installed]\nExit 0")
command(install, "error: already installed: motd\nExit 1")
command("pacman -T motd motd-data>=1.9", "Exit 0")
command("linux /ram/bin/motd", "Welcome to XilianOS, Cyrene!\nExit 0")
video = None
if args.desktop:
    from desktop_i386 import Wide
    video = Wide()
    command("gui", "UI GUI Home Files [HD]")
    command("ui apps", "UI GUI Apps 1/5 [HD]")
    # Only executables appear. Matching "m" yields System, motd and
    # pacman, not the newly installed data file motd.txt.
    command("ui find m", "UI GUI Apps 1/3 [HD]")
    filtered = command("ui next", "UI GUI Apps 2/3 [HD]")
    confirm = command("ui open", "UI GUI Confirm motd [HD]")
    command("ui launch", "Welcome to XilianOS, Cyrene!\nExit 0\nUI Shell")
command("pacman -R --noconfirm motd", "removed motd 1.0-1\nExit 0")
# A second install must reuse the provider and leave its original record.
command(install, "installed motd 1.0-1\nExit 0")
command("pacman -R --noconfirm motd", "removed motd 1.0-1\nExit 0")
command("pacman -R --noconfirm motd-data", "removed motd-data 1.10-1\nExit 0")
command("pacman -Q", "pacman 3.5.4-1\nExit 0")
command("pacman -Slq", "motd\nmotd-data\nExit 0")
boot(args.kernel.read_bytes(), tuple(cases), packets, video=video)
if video:
    before, after = video.frames[filtered][0], video.frames[confirm][0]
    if not before or not after or before == after:
        raise AssertionError("Expected distinct application picker and confirmation frames")
    if args.preview:
        from desktop_i386 import save_frames
        save_frames([("Applications", "applications.png", before),
                     ("Confirm launch", "confirm-launch.png", after)], args.preview)
print("XILIANOS PACMAN OFFLINE SYNC PASS")
