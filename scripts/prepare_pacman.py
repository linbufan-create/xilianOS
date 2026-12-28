# SPDX-License-Identifier: GPL-3.0-only
"""Verify and stage Arch's pacman and libalpm sources without running upstream code."""
import argparse
from hashlib import sha256
from http.client import HTTPException
from io import BytesIO
from pathlib import Path
import re
import tarfile
from tempfile import TemporaryDirectory
from urllib.request import urlopen

BUILD = Path(__file__).resolve().parents[1] / "build"
RELEASE = "pacman-3.5.4"
ARCHIVE = RELEASE + ".tar.gz"
URL = "https://sources.archlinux.org/other/pacman/" + ARCHIVE
SHA256 = "8dae177eaca66a521bbc2582a6919c9682e161b457871d03a340410d50fb7e45"
SIZE = 1676599
REQUIRED = {"COPYING", "src/pacman/pacman.c", "src/pacman/query.c",
            "lib/libalpm/alpm.c", "lib/libalpm/be_local.c"}


def member_path(member):
    parts = member.name.split("/")
    if parts[0] != RELEASE or member.type not in (
            tarfile.REGTYPE, tarfile.AREGTYPE, tarfile.DIRTYPE):
        raise ValueError(f"unexpected tar member: {member.name!r}")
    for part in parts:
        if (not re.fullmatch(r"[a-zA-Z0-9_@+~.-]+", part) or part.endswith(".")
                or re.fullmatch(r"con|prn|aux|nul|com[0-9]|lpt[0-9]",
                                part.split(".")[0], re.I)):
            raise ValueError(f"unsafe tar path: {member.name!r}")
    return Path(*parts)


def verify_tree(current, expected):
    # Compare against freshly verified bytes, including missing or extra files.
    if current.resolve() == current:
        if expected.is_dir() and current.is_dir():
            names = {path.name for path in expected.iterdir()}
            if names == {path.name for path in current.iterdir()}:
                for name in names:
                    verify_tree(current / name, expected / name)
                return
        elif (expected.is_file() and current.is_file()
              and current.stat().st_size == expected.stat().st_size
              and current.read_bytes() == expected.read_bytes()):
            return
    raise ValueError(f"refusing to overwrite modified source: {current}")


def stage(data, build):
    # Always write into a private, empty tree. Never apply tar metadata or links.
    destination = build / RELEASE
    with TemporaryDirectory(dir=build) as tmp:
        pending = Path(tmp) / RELEASE
        with tarfile.open(fileobj=BytesIO(data), mode="r:gz") as source:
            for member in source:
                path = Path(tmp) / member_path(member)
                if member.isdir():
                    path.mkdir(parents=True, exist_ok=True)
                else:
                    path.parent.mkdir(parents=True, exist_ok=True)
                    with source.extractfile(member) as stream, path.open("xb") as out:
                        out.write(stream.read())
        for name in REQUIRED:
            if not (pending / name).is_file() or not (pending / name).stat().st_size:
                raise ValueError(f"missing upstream source: {name}")
        if destination.exists() or destination.is_symlink():
            verify_tree(destination, pending)
        else:
            pending.rename(destination)
    return destination


def prepare(archive=None):
    if BUILD.resolve() != BUILD:
        raise ValueError("build directory must not be redirected")
    BUILD.mkdir(exist_ok=True)
    cache = BUILD / ARCHIVE
    if archive is not None or cache.exists():
        with (archive or cache).open("rb") as stream:
            data = stream.read(SIZE + 1)
    else:
        with urlopen(URL, timeout=30) as stream:
            data = stream.read(SIZE + 1)
    if len(data) != SIZE or sha256(data).hexdigest() != SHA256:
        raise ValueError(f"SHA-256 mismatch, expected {SHA256} for {ARCHIVE}")
    if not cache.exists():
        with cache.open("xb") as stream:
            stream.write(data)
    return stage(data, BUILD)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, help="use a local source tarball offline")
    try:
        source = prepare(parser.parse_args().archive)
    except (OSError, HTTPException, tarfile.TarError, ValueError) as error:
        parser.exit(1, f"pacman source preparation failed: {error}\n")
    print(f"Verified {ARCHIVE} SHA-256 {SHA256}\nSource: {source}")
