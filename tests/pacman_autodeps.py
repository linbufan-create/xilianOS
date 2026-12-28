# SPDX-License-Identifier: GPL-3.0-only
"""Upgrade an installed i386 app to a release with a new dependency."""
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


parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("kernel", nargs="?", type=Path, default=IMAGE)
parser.add_argument("--legacy", action="store_true", help="require the ENOSYS stat64 fallback")
parser.add_argument("--named", action="store_true", help="upgrade motd-data separately before motd")
args = parser.parse_args()
kernel = args.kernel.read_bytes()
bootstrap = image("pacman_bootstrap")
if bootstrap.count(image("pacman")) != 1:
    raise AssertionError("Rebuild pacman_bootstrap.elf")
transfer(bootstrap, "ELF OK\r\npacman 3.5.4-1 staged in RAMFS\r\nExit 0")
archives = ["pm_motd_data", "pm_motd_gzip", "pm_split_app_gzip",
            "pm_split_data_gzip", "pm_split_news_gzip"]
for i, name in enumerate(archives):
    transfer(image(name), "ELF OK\r\nArchive ready\r\nExit 0", f" init 48fe000{i}")
command("mkdir /ram/repo", "OK")
command("cp /ram/t48fe0000/a /ram/repo/base.pkg.tar", "OK")
command("cp /ram/t48fe0001/a /ram/repo/old.pkg.tar.gz", "OK")
command("pacman -S --noconfirm motd", "installed motd-data 1.10-1\ninstalled motd 1.0-1\nExit 0")
command("rm /ram/repo/old.pkg.tar.gz", "OK")
command("rm /ram/repo/base.pkg.tar", "OK")
command("cp /ram/t48fe0002/a /ram/repo/app.pkg.tar.gz", "OK")
command("cp /ram/t48fe0003/a /ram/repo/data.pkg.tar.gz", "OK")
refused = ("error: motd-data requires motd-news=1.0-1\n"
           "error: failed to prepare transaction (could not satisfy dependencies)\nExit 1")
commit = "pacman -S --noconfirm motd-data" if args.named else "pacman -Su --noconfirm"
command("pacman -Sp motd-data" if args.named else "pacman -Sup", refused)
command(commit, refused)
command("ls /ram/db/db.lck", "Not found")
command("linux /ram/bin/motd -n", "Usage: motd\nExit 2")
command("cp /ram/t48fe0004/a /ram/repo/news.pkg.tar.gz", "OK")
command("pacman -Qu", "motd 1.0-1 -> 1.2-1\nmotd-data 1.10-1 -> 1.12-1\nExit 0")
command("write /ram/db/db.lck held", "OK")
if args.named:
    command("pacman -Sp --print-format=%n-%v motd-data", "motd-news-1.0-1\nmotd-data-1.12-1\nExit 0")
    # motd would require changing an installed provider, outside one named upgrade.
    command("pacman -Sp motd", "error: motd requires motd-data=1.12-1\n"
            "error: failed to prepare transaction (could not satisfy dependencies)\nExit 1")
else:
    command("pacman -Sup --print-format=%n-%v", "motd-news-1.0-1\nmotd-data-1.12-1\nmotd-1.2-1\nExit 0")
command("cat /ram/db/db.lck", "held")
command("rm /ram/db/db.lck", "OK")
command("ls /ram/bin/news.txt", "Not found")
# Hold the data record open. Only -Su removes the consumer before failing.
command("cd /ram/db/local/motd-data-1.10-1", "OK")
command(commit, "error: failed to commit transaction (could not remove database entry)\nExit 1")
command("cd /ram", "OK")
command("pacman -Qqkk", "Exit 0")
command("pacman -Qdq", "motd-data\nExit 0")
command("ls /ram/bin/news.txt", "Not found")
command("ls /ram/db/local/motd-news-1.0-1", "Not found")
command("linux /ram/bin/motd", "Welcome to XilianOS, Cyrene!\nExit 0")
# 46 of 64 nodes are in use: root and bootstrap (9), five exclusive
# fixtures (25), repository (4), original packages (8). Leave four free.
# After locking and removing the target(s), the client can create 7
# nodes for -S or 11 for -Su, one short of the last files record. Both
# must undo the fresh install. Only -Su has a completed replacement too.
# Do not run a capacity test on the live board.
for i in range(14):
    command(f"mkdir /ram/fill{i}", "OK")
last = "motd-data-1.12-1" if args.named else "motd-1.2-1"
command(commit, f"error: could not open file /ram/db/local/{last}/files: No space left on device\n"
                "error: failed to commit transaction (could not update database)\nExit 1")
for path in ("bin/news.txt", "db/db.lck", "db/local/motd-news-1.0-1",
             "db/local/motd-data-1.12-1", "db/local/motd-1.2-1"):
    command("ls /ram/" + path, "Not found")
command("pacman -Q", "motd 1.0-1\nmotd-data 1.10-1\npacman 3.5.4-1\nExit 0")
command("pacman -Qdq", "motd-data\nExit 0")
command("pacman -Qqkk", "Exit 0")
command("linux /ram/bin/motd", "Welcome to XilianOS, Cyrene!\nExit 0")
for i in range(14):
    command(f"rmdir /ram/fill{i}", "OK")
if args.named:
    command(commit, "installed motd-news 1.0-1\nupgraded motd-data 1.12-1\nExit 0")
    command("pacman -Qqkk", "Exit 0")
    command("pacman -Qu", "motd 1.0-1 -> 1.2-1\nExit 0")
    command("pacman -Qdq", "motd-data\nmotd-news\nExit 0")
    command("linux /ram/bin/motd -n", "Usage: motd\nExit 2")
    command("pacman -S --noconfirm motd", "upgraded motd 1.2-1\nExit 0")
else:
    command(commit, "installed motd-news 1.0-1\nupgraded motd-data 1.12-1\nupgraded motd 1.2-1\nExit 0")
command("pacman -Qd", "motd-data 1.12-1\nmotd-news 1.0-1\nExit 0")
command("pacman -Qdt", "Exit 1")
command("pacman -Qe motd", "motd 1.2-1\nExit 0")
command("pacman -Qo /ram/bin/news.txt", "/ram/bin/news.txt is owned by motd-news 1.0-1\nExit 0")
command("pacman -Qqkk", "Exit 0")
command("pacman -Sup", "Exit 0")
command("linux /ram/bin/motd -n", "News supplied by motd-news 1.0-1.\nExit 0")
command("pacman -Rs --noconfirm motd",
        "removed motd 1.2-1\nremoved motd-data 1.12-1\nremoved motd-news 1.0-1\nExit 0")
command("pacman -Q", "pacman 3.5.4-1\nExit 0")
command("ls /ram/db/db.lck", "Not found")
for name in ("app", "data", "news"):
    command(f"rm /ram/repo/{name}.pkg.tar.gz", "OK")
command("rmdir /ram/repo", "OK")
for i, name in enumerate(archives):
    transfer(image(name), "ELF OK\r\nFixture removed\r\nExit 0", f" clean 48fe000{i}")
calls = []
boot(kernel, tuple(cases), packets, syscalls=calls)
# libalpm checks the local database with access(F_OK). On the pre-access
# kernel the wrapper must immediately retry stat64 on the same pathname.
# The new kernel handles both present and absent names without that retry.
checks = 0
for i, (index, nr, path, mode) in enumerate(calls):
    if nr != 33 or cases[index][0] != commit:
        continue
    checks += 1
    fallback = i + 1 < len(calls) and calls[i+1][:3] == (index, 195, path)
    if mode != 0 or fallback != args.legacy:
        raise AssertionError(f"Unexpected access mode {mode} or stat64 fallback {fallback}")
if not checks:
    raise AssertionError(f"No access syscall observed in {commit}")
print("XILIANOS PACMAN ACCESS", "LEGACY" if args.legacy else "DIRECT", "PASS", checks)
print("XILIANOS PACMAN NAMED DEPENDENCIES PASS" if args.named else "XILIANOS PACMAN AUTO DEPENDENCIES PASS")
