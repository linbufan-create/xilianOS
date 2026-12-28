# SPDX-License-Identifier: GPL-3.0-only
"""Use a packaged Linux utility to change and restore another package's mode."""
import argparse
from pathlib import Path
import tarfile

from boot_i386 import IMAGE, boot
from uart_elf import cases, packets, transfer


def image(name):
    return IMAGE.with_name(name + ".elf").read_bytes()


def command(text, output):
    if len(text) > 63:
        raise AssertionError(text)
    cases.append((text, output.replace("\n", "\r\n")))


parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("kernel", nargs="?", type=Path, default=IMAGE)
parser.add_argument("--legacy", action="store_true", help="require ENOSYS on old kernels")
args = parser.parse_args()
bootstrap = image("pacman_bootstrap")
if bootstrap.count(image("pacman")) != 1:
    raise AssertionError("Rebuild pacman_bootstrap.elf")
archive = IMAGE.with_name("chmod-1.0-1-i386.pkg.tar.gz")
carrier = image("pm_chmod_gzip")
with tarfile.open(archive, "r:gz") as tar:
    if tar.extractfile("bin/chmod").read() != image("chmod_tool") or carrier.count(archive.read_bytes()) != 1:
        raise AssertionError("Rebuild scripts/pacman_demo.py --chmod")
transfer(bootstrap, "ELF OK\r\npacman 3.5.4-1 staged in RAMFS\r\nExit 0")
transfer(image("pm_motd_data"), "ELF OK\r\nSaved /ram/local.pkg.tar\r\nExit 0", " put")
transfer(carrier, "ELF OK\r\nSaved /ram/local.pkg.tar.gz\r\nExit 0", " put")
command("pacman -U --noconfirm /ram/local.pkg.tar", "installed motd-data 1.10-1\nExit 0")
command("pacman -U --noconfirm /ram/local.pkg.tar.gz", "installed chmod 1.0-1\nExit 0")
command("pacman -Qqkk", "Exit 0")
tool, path = "linux /ram/bin/chmod", "/ram/bin/motd.txt"
command(f"{tool} 0888 {path}", "Usage: chmod MODE FILE\nExit 2")
command("pacman -Qqkk motd-data", "Exit 0")
if args.legacy:
    command(f"{tool} 600 {path}", "chmod: not supported by this kernel\nExit 1")
else:
    command(f"{tool} 600 {path}", "Exit 0")
    command("pacman -Qqk motd-data", "Exit 0")
    command("pacman -Qqkk motd-data", f"motd-data {path}\nExit 1")
    # The read-only preview checks the fingerprint during preparation.
    # A real single removal must recheck it at the commit boundary.
    command("pacman -Rp motd-data",
            "error: failed to prepare transaction (invalid or corrupted package)\nExit 1")
    command("pacman -R --noconfirm motd-data",
            "error: failed to commit transaction (could not remove database entry)\nExit 1")
    command("ls /ram/db/db.lck", "Not found")
    command("pacman -Qqkk motd-data", f"motd-data {path}\nExit 1")
    command(f"{tool} 0644 {path}", "Exit 0")
    command(f"{tool} 755 /ram/missing", "chmod: cannot change mode\nExit 1")
command("pacman -Qqkk", "Exit 0")
command("cat " + path, "Welcome to XilianOS, Cyrene!")
command("pacman -R --noconfirm motd-data", "removed motd-data 1.10-1\nExit 0")
command("pacman -R --noconfirm chmod", "removed chmod 1.0-1\nExit 0")
command("pacman -Q", "pacman 3.5.4-1\nExit 0")
command("ls /ram/db/db.lck", "Not found")
boot(args.kernel.read_bytes(), tuple(cases), packets)
print("XILIANOS PACMAN CHMOD LEGACY ENOSYS PASS" if args.legacy else "XILIANOS PACMAN CHMOD PASS")
