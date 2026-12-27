# SPDX-License-Identifier: GPL-3.0-only
"""Package the Linux uname probe or a set of i386 tools for UART transfer."""
import argparse
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import re
import shutil
import subprocess
import tarfile
import tempfile
import zlib

ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT / "build"


def guest(source, output):
    subprocess.run(["pwsh", "-NoProfile", "-File", ROOT / "scripts/build_app.ps1",
                    "-LinuxAbi", "-Source", source, "-Output", output], check=True)
    listing = subprocess.check_output(["objdump", "-d", "-Mintel", output], text=True)
    if re.search(r"\s(?:rep(?:n?z)?|bt|bsf|bsr)\s", listing):
        raise ValueError(f"unsupported compact instruction in {output}")


def package(name, description, files):
    total = sum(map(len, files.values()))
    info = (f"pkgname = {name}\npkgver = 1.0-1\narch = i386\nsize = {total}\n"
            f"pkgdesc = {description}\nlicense = GPL3\n").encode()
    output = BytesIO()
    with tarfile.open(fileobj=output, mode="w", format=tarfile.USTAR_FORMAT) as tar:
        for path, content in [(".PKGINFO", info), *files.items()]:
            entry = tarfile.TarInfo(path)
            entry.mode, entry.size = 0o644 if path == ".PKGINFO" else 0o755, len(content)
            tar.addfile(entry, BytesIO(content))
    output.seek(0)
    offsets = []
    with tarfile.open(fileobj=output, mode="r:") as tar:
        for path, content in files.items():
            item = tar.getmember(path)
            if tar.extractfile(item).read() != content:
                raise ValueError(f"payload mismatch for {path}")
            offsets.append((path, item.offset_data, len(content)))
    return output.getvalue(), offsets


def transport(carrier, blob, *, fixture=False, offsets=None):
    # External packages stay opaque to the host. The i386 client checks them.
    source = carrier.with_suffix(".c")
    with source.open("x", encoding="ascii", newline="\n") as stream:
        if fixture:
            stream.write("#define DEMO_ROOT 1\n")
        if blob.startswith(b"\x1f\x8b"):
            stream.write("#define GZIP_PACKAGE 1\n")
        if offsets:
            stream.write("#define VERIFY_FILES 1\n")
            stream.write("static const struct { const char *path; unsigned offset, size; } "
                         "expected[] = {\n")
            for path, offset, size in offsets:
                stream.write(f'  {{"/{path}", {offset}, {size}}},\n')
            stream.write("};\n")
        stream.write("static const unsigned char archive[] = {\n")
        for i in range(0, len(blob), 32):
            stream.write(",".join(str(b) for b in blob[i:i+32]) + ",\n")
        stream.write('};\n#include "../../ports/pacman/deliver.c"\n')
    guest(source, carrier)
    if carrier.read_bytes().count(blob) != 1:
        raise ValueError("missing or duplicate package in transport")


def publish(item):
    shutil.copyfile(item, BUILD / item.name)
    print(item.name, sha256(item.read_bytes()).hexdigest())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--tools", action="store_true", help="bundle echo, id, uname and wc")
    group.add_argument("--archive", type=Path, help="wrap a local .pkg.tar or .pkg.tar.gz for put")
    args = parser.parse_args()
    BUILD.mkdir(exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix="obj_pmdemo_", dir=BUILD))
    if args.archive:
        if not args.archive.is_file():
            parser.error("expected a regular file")
        with args.archive.open("rb") as incoming:
            blob = incoming.read(131073)
        if not blob or len(blob) > 131072 or (len(blob) % 512 and not blob.startswith(b"\x1f\x8b")):
            parser.error("expected tar or gzip data up to 128 KiB")
        carrier = work / "pm_transfer.elf"
        transport(carrier, blob)
        publish(carrier)
        return
    # Deliberately put the multi-file archive in a different order from
    # libalpm's file list so the test exercises non-monotonic payload offsets.
    if args.tools:
        name, stem = "xostools", "pm_tools"
        description = "Small Linux i386 command line utilities"
        programs = ("wc", "id", "uname", "echo")
    else:
        name, stem = "machine", "pm_deliver"
        description = "Query the Linux uname system call"
        programs = ("uname",)
    files = {}
    for item in programs:
        filename = item if args.tools else name
        payload = work / (filename + ".elf")
        guest(ROOT / "apps/tools" / (item + ".c"), payload)
        files["bin/" + filename] = payload.read_bytes()
    blob, offsets = package(name, description, files)
    archive = work / (name + "-1.0-1-i386.pkg.tar")
    archive.write_bytes(blob)
    carrier = work / (stem + ".elf")
    transport(carrier, blob, fixture=True, offsets=offsets)
    codec = zlib.compressobj(level=9, wbits=31)
    packed = codec.compress(blob) + codec.flush()
    compressed = work / (archive.name + ".gz")
    compressed.write_bytes(packed)
    # Only gzip bytes are carried to the target. The plain carrier is a
    # separate verifier that is sent after installation has finished.
    gz_guest = work / (stem + "_gzip.elf")
    transport(gz_guest, packed, fixture=True)
    image = gz_guest.read_bytes()
    if any(data in image for data in files.values()) or zlib.decompress(packed, 31) != blob:
        raise ValueError("invalid compressed package fixture")
    if not args.tools:
        publish(payload)
    for item in archive, carrier, compressed, gz_guest:
        publish(item)


if __name__ == "__main__":
    main()
