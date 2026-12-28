# SPDX-License-Identifier: GPL-3.0-only
"""Turn the reviewed one-program xaur ports into a Linux i386 RAMFS courier."""
from hashlib import sha256
from pathlib import Path
import re
import sys
import subprocess
import tempfile

import pacman_demo as pm

ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT / "build"
MAX_PACKAGES = 8  # Offline catalog limit in ports/pacman/transaction.h
MAX_TOTAL = 256 * 1024


def read_input(path, limit):
    if path.resolve() != path or not path.is_file() or not 0 < path.stat().st_size <= limit:
        raise ValueError(f"Invalid repository input: {path}")
    with path.open("rb") as stream:
        data = stream.read(limit + 1)
    if not 0 < len(data) <= limit:
        raise ValueError(f"Invalid repository size: {path}")
    return data


def packages(recipes):
    # The caller selects trusted local recipes, never remote metadata or shell.
    if not 1 <= len(recipes) <= MAX_PACKAGES:
        raise ValueError("Expected one to eight reviewed packages")
    seen = set()
    total = 0
    result = []
    for recipe in recipes:
        name = recipe.name
        if (not re.fullmatch("[a-z0-9][a-z0-9.+_-]{0,22}", name) or name in seen
                or len(recipe.version) > 23 or not re.fullmatch("[a-zA-Z0-9][a-zA-Z0-9._+]*-[0-9]+", recipe.version)
                or not re.fullmatch("[ -~]{1,127}", recipe.description)
                or recipe.programs != (name,)):
            raise ValueError(f"Invalid or duplicate port: {name!r}")
        seen.add(name)
        elf = read_input(BUILD / f"makepkg_{name}.elf", 96 * 1024)
        archive = read_input(BUILD / recipe.filename, 128 * 1024)
        expected, offsets = pm.package(name, recipe.description, {"bin/" + name: elf},
                                       version=recipe.version)
        if archive != expected:
            raise ValueError(f"Archive differs from the local build: {name}")
        total += len(archive)
        if total > MAX_TOTAL:
            raise ValueError("Repository archives exceed 256 KiB")
        result.append((name, archive, offsets[0][1], len(elf)))
    return result


def build(recipes):
    entries = packages(recipes)
    marker = sha256()
    target = BUILD / "pm_aur.elf"
    if target.resolve() != target:
        raise ValueError("Redirected carrier path")
    with tempfile.TemporaryDirectory(prefix="obj_aur_repo_", dir=BUILD) as temp:
        work = Path(temp)
        source = work / "repo.c"
        image = work / target.name
        with source.open("x", encoding="ascii", newline="\n") as f:
            f.write("static const unsigned char data[] = {\n")
            for _, archive, _, _ in entries:
                marker.update(archive)
                for i in range(0, len(archive), 32):
                    f.write(",".join(str(v) for v in archive[i:i+32]) + ",\n")
            f.write("};\n")
            f.write(f'static const unsigned char marker[] = "{marker.hexdigest()}";\n')
            f.write("static const struct { const char *archive, *program; "
                    "unsigned offset, size, start, length; } entries[] = {\n")
            pos = 0
            for name, archive, start, length in entries:
                f.write(f'  {{"/repo/{name}.pkg.tar", "/bin/{name}", '
                        f'{pos}, {len(archive)}, {pos + start}, {length}}},\n')
                pos += len(archive)
            f.write('};\n#include "../../ports/aur/repo.c"\n')
        pm.guest(source, image)
        subprocess.run([sys.executable, "-B", ROOT / "scripts/check_elf.py", image], check=True)
        binary = image.read_bytes()
        if any(binary.count(archive) != 1 for _, archive, _, _ in entries):
            raise ValueError("Missing or duplicate archive in the repository carrier")
        image.replace(target)
    print(target.name, sha256(binary).hexdigest())
    return target
