# SPDX-License-Identifier: GPL-3.0-only
"""Build a reviewed i386 recipe with Git and MSYS2 makepkg for XilianOS."""
import argparse
from dataclasses import dataclass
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
RECIPES = ROOT / "ports/makepkg"


@dataclass(frozen=True)
class Recipe:
    name: str
    version: str
    description: str
    programs: tuple[str, ...]
    sources: tuple[str, ...]

    @property
    def filename(self):
        return f"{self.name}-{self.version}-i386.pkg.tar"


VERCMP = Recipe(
    "vercmp", "3.5.4-1", "Compare two package versions with libalpm", ("vercmp",),
    ("scripts/build_vercmp.ps1", "scripts/prepare_pacman.py", "ports/pacman/entry.s",
     "ports/pacman/strings.c", "ports/pacman/include", "libc", "apps/syscall.h",
     "apps/fileabi.h", "apps/xos.h"))
TEXT = Recipe(
    "xostext", "1.0-1", "Read regular files with cat and head", ("cat", "head"),
    ("scripts/build_app.ps1", "apps/tools/tool.h", "apps/tools/cat.c", "apps/tools/head.c"))
# xaur supplies verified C sources or a pinned tarball, never a remote shell recipe.
BGREP = Recipe(
    "bgrep", "1.0-1", "Binary grep", ("bgrep",),
    ("scripts/build_bgrep.ps1", "scripts/xos_cc.py", "scripts/check_elf.py", "scripts/check_elf.c",
     "kernel/elf32.c", "kernel/elf32.h", "kernel/linux_stack.c", "kernel/linux_stack.h",
     "kernel/linux_abi.h", "third_party/xv6/elf.h", "ports/aur/bgrep", "ports/pacman/entry.s",
     "ports/pacman/getopt.c", "ports/pacman/posix.c", "ports/pacman/strings.c",
     "ports/pacman/include", "libc", "apps/syscall.h", "apps/fileabi.h", "apps/xos.h"))
CSVQUOTE = Recipe(
    "csvquote", "0.r52.baf37fa-1", "smart and simple CSV processing on the command line", ("csvquote",),
    ("scripts/build_csvquote.ps1", "ports/aur/csvquote", "ports/pacman/entry.s",
     "ports/pacman/getopt.c", "ports/pacman/posix.c", "ports/pacman/include",
     "libc", "apps/syscall.h", "apps/fileabi.h", "apps/xos.h"))
MINISED = Recipe(
    "minised", "1.16-2", "Smaller, faster sed implementation", ("minised",),
    ("scripts/build_minised.ps1", "ports/aur/minised", "ports/pacman/entry.s",
     "ports/pacman/posix.c", "ports/pacman/include", "libc", "apps/syscall.h",
     "apps/fileabi.h", "apps/xos.h"))
DDATE = Recipe(
    "ddate", "0.2.2-3", "PERPETUAL DATE CONVERTER FROM GREGORIAN TO POEE CALENDAR", ("ddate",),
    ("scripts/build_ddate.ps1", "ports/aur/ddate", "ports/pacman/entry.s",
     "ports/pacman/include/time.h", "libc", "apps/syscall.h", "apps/fileabi.h", "apps/xos.h"))
GREPCIDR = Recipe(
    "grepcidr", "2.0-1", "Filter IPv4 and IPv6 addresses matching CIDR patterns", ("grepcidr",),
    ("scripts/build_grepcidr.ps1", "ports/aur/grepcidr", "ports/pacman/entry.s",
     "ports/pacman/getopt.c", "ports/pacman/posix.c", "ports/pacman/strings.c",
     "ports/pacman/include", "libc", "apps/syscall.h", "apps/fileabi.h", "apps/xos.h"))
HELLO = Recipe(
    "hello", "2.12.3-1", "Prints Hello World and more", ("hello",),
    ("scripts/build_hello.ps1", "ports/aur/hello", "ports/pacman/entry.s",
     "ports/pacman/getopt.c", "ports/pacman/include/getopt.h", "libc",
     "apps/syscall.h", "apps/fileabi.h", "apps/xos.h"))
HEXD = Recipe(
    "hexd", "1.1.0-1", "colourful, human-friendly hexdump tool", ("hexd",),
    ("scripts/build_hexd.ps1", "ports/aur/hexd", "ports/pacman/entry.s",
     "ports/pacman/getopt.c", "ports/pacman/posix.c", "ports/pacman/strings.c",
     "ports/pacman/include", "libc", "apps/syscall.h", "apps/fileabi.h", "apps/xos.h"))
FEX = Recipe(
    "fex", "2.0.0-1", "Flexible field/token extraction", ("fex",),
    ("scripts/build_fex.ps1", "ports/aur/fex", "ports/pacman/entry.s",
     "ports/pacman/strings.c", "ports/pacman/posix.c", "ports/pacman/include",
     "libc", "apps/syscall.h", "apps/fileabi.h", "apps/xos.h"))
QPRINT = Recipe(
    "qprint", "1.1-1", "Quoted-Printable format (RFC1521) encode / decode.", ("qprint",),
    ("scripts/build_qprint.ps1", "ports/aur/qprint", "ports/pacman/entry.s",
     "ports/pacman/getopt.c", "ports/pacman/posix.c", "ports/pacman/include",
     "libc", "apps/syscall.h", "apps/fileabi.h", "apps/xos.h"))
XDUMP = Recipe(
    "xdump", "1.0.0-1", "Display file contents in hexadecimal and ASCII", ("xdump",),
    ("scripts/build_xdump.ps1", "ports/aur/xdump", "ports/pacman/entry.s",
     "ports/pacman/getopt.c", "ports/pacman/posix.c", "ports/pacman/strings.c",
     "ports/pacman/include", "libc", "apps/syscall.h", "apps/fileabi.h", "apps/xos.h"))
URLENCODE = Recipe(
    "urlencode", "1.6.0-1", "base64-like encoder/decoder for URL percent-encoding", ("urlencode",),
    ("scripts/build_urlencode.ps1", "ports/aur/urlencode", "ports/pacman/entry.s",
     "ports/pacman/posix.c", "ports/pacman/include", "libc", "apps/syscall.h",
     "apps/fileabi.h", "apps/xos.h"))
PACKAGES = {r.name: r for r in (VERCMP, TEXT)}


def makepkg(work, msys, recipe, archive):
    # Use a committed tree, never an unreviewed PKGBUILD from the network.
    repo = subprocess.check_output(["git", "-C", ROOT, "rev-parse", "--show-toplevel"],
                                   text=True).strip()
    git = ["git", "-C", repo, "-c", "core.autocrlf=false"]
    commit = subprocess.check_output([*git, "rev-parse", "--verify", "HEAD"], text=True).strip()
    source = work / "xos.tar"
    subprocess.run([*git, "archive", "--format=tar", "--prefix=xos/", "-o", source,
                    commit, "--", *recipe.sources], check=True)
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
    # All jobs share the invocation-local MSYS2 configuration.
    for path in (RECIPES / recipe.name / "PKGBUILD", RECIPES / "vercmp/makepkg.conf"):
        rel = path.relative_to(ROOT).as_posix()
        pinned = subprocess.check_output([*git, "cat-file", "blob", f"{commit}:{rel}"])
        pinned = pinned.replace(b"\r\n", b"\n")
        if path.resolve() != path or path.read_bytes().replace(b"\r\n", b"\n") != pinned:
            raise ValueError(f"Uncommitted makepkg input in {rel}")
        (work / path.name).write_bytes(pinned)
    if archive is not None:
        inputs = {VERCMP: prepare_pacman.ARCHIVE, MINISED: "minised-1.16.tar.gz",
                  BGREP: "bgrep-1.0.tar.gz"}
        shutil.copyfile(archive, work / inputs.get(recipe, recipe.name + ".c"))
    epoch = subprocess.check_output([*git, "show", "-s", "--format=%ct", commit], text=True).strip()
    env = dict(os.environ, XOS_PORT_SHA256=digest, SOURCE_DATE_EPOCH=epoch,
               MSYSTEM="MSYS", LC_ALL="C")
    subprocess.run([msys / "usr/bin/bash.exe", "--noprofile", "--norc", "-c",
                    'export PATH="/usr/bin:$PATH"; exec /usr/bin/makepkg '
                    '--config "$PWD/makepkg.conf" --nocolor --nosign'],
                   cwd=work, env=env, check=True)
    return work / recipe.filename


def convert(path, recipe, built):
    # Derive the allowlist from the checked-in recipe, never from the tar.
    members = ["bin/" + name for name in recipe.programs]
    if set(built) != set(members) or not all(built.values()):
        raise ValueError("Missing or unexpected compiler output")
    total = sum(map(len, built.values()))
    if total > 96 * 1024:
        raise ValueError("Combined payload exceeds 96 KiB")
    with tarfile.open(path, "r:") as tar:
        entries = tar.getmembers()
        allowed = [".BUILDINFO", ".MTREE", ".PKGINFO", "bin", *members]
        if sorted(item.name for item in entries) != sorted(allowed):
            raise ValueError("Unexpected makepkg package layout")
        for item in entries:
            if not (item.isdir() if item.name == "bin" else item.isreg()):
                raise ValueError("Unexpected makepkg member type")
        if tar.getmember(".PKGINFO").size > 4096:
            raise ValueError("Oversized makepkg metadata")
        meta = tar.extractfile(".PKGINFO").read().decode("ascii")
        for name in members:
            if (tar.getmember(name).size != len(built[name])
                    or tar.extractfile(name).read() != built[name]):
                raise ValueError(f"ELF changed during packaging: {name}")
    expected = {"pkgname": recipe.name, "pkgbase": recipe.name, "arch": "i386",
                "pkgver": recipe.version, "license": "GPL-3.0-only", "size": str(total),
                "pkgdesc": recipe.description}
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
    return pacman_demo.package(recipe.name, recipe.description,
                               {name: built[name] for name in members}, version=recipe.version)


def main(recipe=None):
    parser = argparse.ArgumentParser(description=__doc__)
    if recipe is None:
        parser.add_argument("package", choices=PACKAGES)
    parser.add_argument("--msys", type=Path, default=Path("C:/msys64"))
    parser.add_argument("--archive", type=Path, help="local pacman-3.5.4.tar.gz for vercmp only")
    args = parser.parse_args()
    if recipe is None:
        recipe = PACKAGES[args.package]
    archive = None
    if recipe == VERCMP:
        prepare_pacman.prepare(args.archive)
        archive = args.archive or BUILD / prepare_pacman.ARCHIVE
    elif args.archive:
        parser.error("--archive is only valid for vercmp")
    build(recipe, args.msys, archive)


def build(recipe, msys, archive=None):
    if BUILD.resolve() != BUILD:
        raise ValueError("build directory must not be redirected")
    BUILD.mkdir(exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix="obj_makepkg_", dir=BUILD))
    print("Build directory:", work, flush=True)
    raw = makepkg(work, msys.resolve(), recipe, archive)
    elfs = {}
    for name in recipe.programs:
        elf = work / f"makepkg_{name}.elf"
        shutil.copyfile(work / f"src/xos/build/{name}.elf", elf)
        elfs["bin/" + name] = elf
    subprocess.run([sys.executable, "-B", ROOT / "scripts/check_elf.py", *elfs.values()], check=True)
    blob, offsets = convert(raw, recipe, {name: elf.read_bytes() for name, elf in elfs.items()})
    # Keep the original makepkg archive, including host metadata, private.
    package = work / "board" / recipe.filename
    package.parent.mkdir()
    package.write_bytes(blob)
    carrier = work / f"pm_{recipe.name}.elf"
    pacman_demo.transport(carrier, blob, fixture=True, offsets=offsets)
    for item in (*elfs.values(), package, carrier):
        pacman_demo.publish(item)


if __name__ == "__main__":
    main()
