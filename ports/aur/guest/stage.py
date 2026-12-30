# SPDX-License-Identifier: GPL-3.0-only
"""Prepare a native XilianOS packager and an independent raw-input courier."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
BUILD = ROOT / "build"
sys.path.insert(0, str(ROOT / "scripts"))
import aur_auto
import xos_cc


def compile_program(output, *sources):
    subprocess.run([sys.executable, "-B", ROOT / "scripts/xos_cc.py", "-Werror",
                    "-I", output.parent, "-o", output, *sources], check=True)


def inputs(directory):
    """Use only the manifest, original metadata and compiled program."""
    manifest = json.loads((directory / "manifest.json").read_bytes())
    name = manifest["name"]
    aur_auto.validate_name(name)
    return [(directory / key, manifest["sha256"][key]) for key in ("inputs/.SRCINFO", name + ".elf")]


def stage(directory, work, raw=None):
    if raw is None:
        items = inputs(directory)
    else:
        # Trusted pair supplied separately, even when no host archive exists.
        items = [(path, None) for path in raw]

    with (work / "inputs.h").open("x", encoding="ascii", newline="\n") as out:
        for (symbol, limit), (path, digest) in zip((("srcinfo", 8192), ("program", 96 * 1024)), items):
            if not path.is_file() or path.resolve() != path.absolute() or not 0 < path.stat().st_size <= limit:
                raise ValueError(f"invalid or oversized file: {path}")
            if symbol == "program":
                xos_cc.audit(path.absolute())
            data = path.read_bytes()
            if digest is not None and sha256(data).hexdigest() != digest:
                raise ValueError(f"automatic build digest mismatch: {path}")
            out.write(f"static const unsigned char {symbol}[] = {{\n")
            for i in range(0, len(data), 32):
                out.write(",".join(map(str, data[i:i+32])) + ",\n")
            out.write("};\n")
    compile_program(work / "xmakepkg.elf", HERE / "xmakepkg.c", ROOT / "kernel/elf32.c")
    compile_program(work / "inputs.elf", HERE / "stage.c")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", nargs="?", type=Path, help="trusted xaur --auto result")
    parser.add_argument("--raw", nargs=2, type=Path, metavar=("SRCINFO", "ELF"),
                        help="trusted original metadata and compiled program")
    args = parser.parse_args()
    if (args.directory is None) == (args.raw is None):
        parser.error("provide either an automatic result directory or --raw SRCINFO ELF")
    BUILD.mkdir(exist_ok=True)
    output = Path(tempfile.mkdtemp(prefix="obj_aur_guest_", dir=BUILD))
    stage(args.directory.resolve(strict=True) if args.directory else None, output, args.raw)
    print("Guest packager directory:", output)
