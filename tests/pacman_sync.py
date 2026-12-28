# SPDX-License-Identifier: GPL-3.0-only
"""Run the resident offline client with real Linux i386 ELF archives in RAMFS."""
import argparse
import tarfile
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
command("pacman -Qo /ram/bin/pacman", "/ram/bin/pacman is owned by pacman 3.5.4-1\nExit 0")
command("pacman -Qoq /ram/pm.conf", "pacman\nExit 0")
command("pacman -Qi pacman",
        "Name           : pacman\nVersion        : 3.5.4-1\n"
        "Depends On     : None\nRequired By    : None\n\nExit 0")
command("mkdir /ram/repo", "OK")
command("cp /ram/local.pkg.tar.gz /ram/repo/app.pkg.tar.gz", "OK")
command("pacman -Sl", "offline motd 1.0-1\nExit 0")
command(install, "error: motd requires motd-data>=1.9\nExit 1")
command("ls /ram/db/db.lck", "Not found")
command("cp /ram/local.pkg.tar /ram/repo/data.pkg.tar", "OK")
command("pacman -Slq", "motd\nmotd-data\nExit 0")
command("pacman -Sl", "offline motd 1.0-1\noffline motd-data 1.10-1\nExit 0")
command("pacman -Ss message", "offline/motd 1.0-1\n    Print the message of the day\nExit 0")
command("pacman -Ssq MOTD WelCome", "motd-data\nExit 0")
command("pacman -Ss print text", "Exit 1")
with tarfile.open(IMAGE.with_name("motd-1.0-1-i386.pkg.tar.gz")) as archive:
    app_size = archive.getmember("bin/motd").size
command("pacman --sync --info motd-data motd",
        "Repository     : offline\nName           : motd-data\nVersion        : 1.10-1\n"
        "Depends On     : None\nInstalled Size : 29 bytes\nArchitecture   : i386\n"
        "Description    : Welcome text\n\n"
        "Repository     : offline\nName           : motd\nVersion        : 1.0-1\n"
        f"Depends On     : motd-data>=1.9\nInstalled Size : {app_size} bytes\nArchitecture   : i386\n"
        "Description    : Print the message of the day\n\nExit 0")
command("pacman -Si missing", "error: package 'missing' was not found\nExit 1")
command("ls /ram/db/db.lck", "Not found")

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
command("pacman --sync --search",
        "offline/motd 1.0-1 [installed]\n    Print the message of the day\n"
        "offline/motd-data 1.10-1 [installed]\n    Welcome text\nExit 0")
command(install, "error: already installed: motd\nExit 1")
command("pacman -T motd motd-data>=1.9", "Exit 0")
command("pacman -Qkk", "motd: 1 total file, 0 altered files\n"
        "motd-data: 1 total file, 0 altered files\npacman: 2 total files, 0 altered files\nExit 0")
# Replace the final newline with a printable byte. Size and mode still match.
command("cp /ram/bin/motd.txt /ram/original", "OK")
command("write /ram/bin/motd.txt Welcome to XilianOS, Cyrene!!", "OK")
command("pacman -Qk motd-data", "motd-data: 1 total file, 0 missing files\nExit 0")
command("pacman -Qkk motd-data", "warning: motd-data: /ram/bin/motd.txt (checksum mismatch)\n"
        "motd-data: 1 total file, 1 altered file\nExit 1")
command("pacman -Qqkk", "motd-data /ram/bin/motd.txt\nExit 1")
command("rm /ram/bin/motd.txt", "OK")
command("cp /ram/original /ram/bin/motd.txt", "OK")
command("rm /ram/original", "OK")
command("pacman -Qqkk", "Exit 0")
command("pacman --query --owns /ram/bin/motd /ram/bin/motd.txt",
        "/ram/bin/motd is owned by motd 1.0-1\n"
        "/ram/bin/motd.txt is owned by motd-data 1.10-1\nExit 0")
command("pacman -Qoq /ram/bin/motd.txt /ram/bin/motd", "motd-data\nmotd\nExit 0")
command("pacman -Qo /ram/repo/app.pkg.tar.gz",
        "error: No package owns /ram/repo/app.pkg.tar.gz\nExit 1")
for path in ("/ram/bin/../bin/motd", "/ram/bin/motd/", "/ram//bin/motd", "/ram/bin"):
    command("pacman -Qo " + path, "error: invalid ownership path: " + path + "\nExit 1")
command("pacman --query --info motd motd-data",
        "Name           : motd\nVersion        : 1.0-1\n"
        "Depends On     : motd-data>=1.9\nRequired By    : None\n\n"
        "Name           : motd-data\nVersion        : 1.10-1\n"
        "Depends On     : None\nRequired By    : motd\n\nExit 0")
command("ls /ram/db/db.lck", "Not found")
command("linux /ram/bin/motd", "Welcome to XilianOS, Cyrene!\nExit 0")
video = None
if args.desktop:
    from desktop_i386 import Wide
    video = Wide()
    home = command("gui", "UI GUI Home Files [HD]")
    command("ui apps", "UI GUI Apps 1/5 [HD]")
    # The prefix motd ranks above System and pacman. The installed
    # motd.txt is data, so there are only three matches.
    filtered = command("ui find m", "UI GUI Apps 1/3 [HD]")
    system = command("ui next", "UI GUI Apps 2/3 [HD]")
    command("ui next", "UI GUI Apps 3/3 [HD]")
    command("ui open", "UI GUI Confirm pacman Args [HD]")
    command("ui back", "UI GUI Apps 3/3 [HD]")
    wrapped = command("ui next", "UI GUI Apps 1/3 [HD]")
    confirm = command("ui open", "UI GUI Confirm motd Args [HD]")
    status = "UI GUI Output motd 1/1 [HD]"
    result = command("ui launch", "Welcome to XilianOS, Cyrene!\nExit 0\n" + status)
    restored = command("ui open", "UI GUI Home Files [HD]")
    replay = command("ui output", status)
    closed = command("ui back", "UI GUI Home Files [HD]")
    # Clearing launcher history must leave the installed applications,
    # pacman metadata and the previous program's output intact.
    command("ui apps", "UI GUI Apps 1/5 [HD]")
    command("ui recent", "UI GUI Apps 1/1 Recent [HD]")
    command("ui forget", "UI GUI Clear Recent [HD]")
    command("ui forget all", "UI GUI Apps 0/0 Recent [HD]")
    command("ui back", "UI GUI Home Files [HD]")
    after_clear = command("ui output", status)
    command("ui back", "UI GUI Home Files [HD]")
    command("ui exit", "UI Shell")
    command("pacman -Qsq message", "motd\nExit 0")
    command("pacman -Qqkk", "Exit 0")
    command("linux /ram/bin/motd", "Welcome to XilianOS, Cyrene!\nExit 0")
command("pacman -R --noconfirm motd", "removed motd 1.0-1\nExit 0")
command("pacman -Qi motd-data",
        "Name           : motd-data\nVersion        : 1.10-1\n"
        "Depends On     : None\nRequired By    : None\n\nExit 0")
command("pacman -Qo /ram/bin/motd", "error: invalid ownership path: /ram/bin/motd\nExit 1")
# A second install must reuse the provider and leave its original record.
command(install, "installed motd 1.0-1\nExit 0")
command("pacman -R --noconfirm motd", "removed motd 1.0-1\nExit 0")
command("pacman -R --noconfirm motd-data", "removed motd-data 1.10-1\nExit 0")
command("pacman -Q", "pacman 3.5.4-1\nExit 0")
command("pacman -Slq", "motd\nmotd-data\nExit 0")
boot(args.kernel.read_bytes(), tuple(cases), packets, video=video)
if video:
    before, after = video.frames[filtered][0], video.frames[confirm][0]
    if before == video.frames[system][0] or before != video.frames[wrapped][0]:
        raise AssertionError("Expected the initial motd selection after wrapping")
    output = video.frames[result][0]
    if not all((before, after, output)) or len({before, after, output}) != 3:
        raise AssertionError("Expected distinct picker, confirmation and output frames")
    if video.frames[after_clear][0] != output:
        raise AssertionError("Clearing recent apps changed program output")
    print("XILIANOS PACMAN RECENT CLEAR PASS")
    if video.frames[replay][0] != output or any(
            video.frames[i][0] != video.frames[home][0] for i in (restored, closed)):
        raise AssertionError("Reopening output must preserve both output and desktop")
    if args.preview:
        from desktop_i386 import save_frames
        save_frames([("Applications", "applications.png", before),
                     ("Confirm launch", "confirm-launch.png", after),
                     ("Program output", "program-output.png", output)], args.preview)
print("XILIANOS PACMAN OFFLINE SYNC PASS")
