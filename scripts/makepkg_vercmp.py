# SPDX-License-Identifier: GPL-3.0-only
"""Build vercmp with the PC's Git and MSYS2 makepkg for XilianOS pacman."""
import argparse
from hashlib import sha256
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import tempfile

import pacman_demo
import prepare_pacman

ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT / "build"
RECIPE = ROOT / "ports/makepkg/vercmp"
NAME = "vercmp-3.5.4-1-i386.pkg.tar"
PORT = ["scripts/build_vercmp.ps1", "scripts/prepare_pacman.py", "ports/pacman/entry.s",
        "ports/pacman/strings.c", "ports/pacman/include", "libc", "apps/syscall.h",
        "apps/fileabi.h", "apps/xos.h"]


def makepkg(work, msys, archive):
    # Use a committed tree, never an unreviewed PKGBUILD from the network.
    repo = subprocess.check_output(["git", "-C", ROOT, "rev-parse", "--show-toplevel"],
                                   text=True).strip()
    git = ["git", "-C", repo, "-c", "core.autocrlf=false"]
    commit = subprocess.check_output([*git, "rev-parse", "--verify", "HEAD"], text=True).strip()
    source = work / "xos.tar"
    subprocess.run([*git, "archive", "--format=tar", "--prefix=xos/", "-o", source,
                    commit, "--", *PORT], check=True)
    # An isolated regression tree may live below the checkout. Require the
    # build inputs there and in the committed snapshot to agree.
    with tarfile.open(source, "r:") as tar:
        for item in tar:
            if item.isdir():
                continue
            if not item.isreg() or not item.name.startswith("xos/"):
                raise ValueError("Unexpected Git archive member")
            expected = (ROOT / item.name[4:]).read_bytes().replace(b"\r\n", b"\n")
            if tar.extractfile(item).read().replace(b"\r\n", b"\n") != expected:
                raise ValueError(f"Uncommitted port change in {item.name}")
    digest = sha256(source.read_bytes()).hexdigest()
    print("XilianOS Git", commit, "port SHA256", digest, flush=True)
    for name in ("PKGBUILD", "makepkg.conf"):
        (work / name).write_text((RECIPE / name).read_text(encoding="ascii"),
                                 encoding="ascii", newline="\n")
    shutil.copyfile(archive, work / prepare_pacman.ARCHIVE)
    epoch = subprocess.check_output([*git, "show", "-s", "--format=%ct", commit], text=True).strip()
    env = dict(os.environ, XOS_PORT_SHA256=digest, SOURCE_DATE_EPOCH=epoch,
               MSYSTEM="MSYS", LC_ALL="C")
    subprocess.run([msys / "usr/bin/bash.exe", "--noprofile", "--norc", "-c",
                    'export PATH="/usr/bin:$PATH"; exec /usr/bin/makepkg '
                    '--config "$PWD/makepkg.conf" --nocolor --nosign'],
                   cwd=work, env=env, check=True)
    return work / NAME


def convert(path, built):
    # A narrow adapter, not a general Arch package importer. Do not drop
    # unknown dependency rules, install scripts or additional payloads.
    with tarfile.open(path, "r:") as tar:
        entries = tar.getmembers()
        if sorted(item.name for item in entries) != [
                ".BUILDINFO", ".MTREE", ".PKGINFO", "bin", "bin/vercmp"]:
            raise ValueError("Unexpected makepkg package layout")
        for item in entries:
            if not (item.isdir() if item.name == "bin" else item.isreg()):
                raise ValueError("Unexpected makepkg member type")
        if tar.getmember(".PKGINFO").size > 4096 or tar.getmember("bin/vercmp").size > 65536:
            raise ValueError("Oversized makepkg member")
        meta = tar.extractfile(".PKGINFO").read().decode("ascii")
        payload = tar.extractfile("bin/vercmp").read()
    if not 0 < len(payload) <= 65536 or payload != built:
        raise ValueError("ELF changed during packaging or exceeds 64 KiB")
    expected = {"pkgname": "vercmp", "pkgbase": "vercmp", "arch": "i386",
                "pkgver": "3.5.4-1", "license": "GPL-3.0-only", "size": str(len(payload)),
                "pkgdesc": "Compare two package versions with libalpm"}
    optional = {"packager", "url", "builddate", "xdata"}
    fields = {}
    for line in meta.splitlines():
        if not line or line.startswith("#"):
            continue
        key, sep, value = line.partition(" = ")
        if not sep or key in fields or (key not in optional and key not in expected):
            raise ValueError("Unexpected makepkg field: " + key)
        fields[key] = value
    if (any(fields.get(key) != value for key, value in expected.items())
            or fields.get("xdata", "pkgtype=pkg") != "pkgtype=pkg"):
        raise ValueError("Unexpected makepkg metadata")
    # MSYS2 may store ELF files as 0644 on NTFS. Restore the recipe's
    # install -m755 only after matching the exact compiler output.
    return pacman_demo.package(fields["pkgname"], fields["pkgdesc"],
                               {"bin/vercmp": payload}, version=fields["pkgver"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--msys", type=Path, default=Path("C:/msys64"))
    parser.add_argument("--archive", type=Path, help="verified pacman-3.5.4.tar.gz for offline builds")
    args = parser.parse_args()
    prepare_pacman.prepare(args.archive)
    work = Path(tempfile.mkdtemp(prefix="obj_makepkg_", dir=BUILD))
    print("Build directory:", work, flush=True)
    raw = makepkg(work, args.msys.resolve(), args.archive or BUILD / prepare_pacman.ARCHIVE)
    elf = work / "makepkg_vercmp.elf"
    shutil.copyfile(work / "src/xos/build/vercmp.elf", elf)
    subprocess.run([sys.executable, "-B", ROOT / "scripts/check_elf.py", elf], check=True)
    blob, offsets = convert(raw, elf.read_bytes())
    # Retain makepkg's original archive in the private build directory.
    package = work / "board" / NAME
    package.parent.mkdir()
    package.write_bytes(blob)
    carrier = work / "pm_vercmp.elf"
    pacman_demo.transport(carrier, blob, fixture=True, offsets=offsets)
    for item in (elf, package, carrier):
        pacman_demo.publish(item)


if __name__ == "__main__":
    main()
