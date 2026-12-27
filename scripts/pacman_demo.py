# SPDX-License-Identifier: GPL-3.0-only
"""Package the Linux uname probe and build a one-shot archive transport guest."""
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


def package(data):
    info = (f"pkgname = machine\npkgver = 1.0-1\narch = i386\nsize = {len(data)}\n"
            "pkgdesc = Query the Linux uname system call\nlicense = GPL3\n").encode()
    output = BytesIO()
    with tarfile.open(fileobj=output, mode="w", format=tarfile.USTAR_FORMAT) as tar:
        for name, content, mode in [(".PKGINFO", info, 0o644), ("bin/machine", data, 0o755)]:
            entry = tarfile.TarInfo(name)
            entry.mode, entry.size = mode, len(content)
            tar.addfile(entry, BytesIO(content))
    output.seek(0)
    with tarfile.open(fileobj=output, mode="r:") as tar:
        item = tar.getmember("bin/machine")
        if tar.extractfile(item).read() != data:
            raise ValueError("payload mismatch")
        return output.getvalue(), item.offset_data


def transport(work, carrier, blob, *, fixture=False, offset=None, size=None):
    # External packages stay opaque to the host. The i386 client checks them.
    source = carrier.with_suffix(".c")
    with source.open("x", encoding="ascii", newline="\n") as stream:
        if fixture:
            stream.write("#define DEMO_ROOT 1\n")
        if blob.startswith(b"\x1f\x8b"):
            stream.write("#define GZIP_PACKAGE 1\n")
        if offset is not None:
            stream.write(f"#define PAYLOAD_OFFSET {offset}\n#define PAYLOAD_SIZE {size}\n")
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
    parser.add_argument("--archive", type=Path, help="wrap a local .pkg.tar or .pkg.tar.gz for put")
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
        transport(work, carrier, blob)
        publish(carrier)
        return
    payload, carrier = work / "machine.elf", work / "pm_deliver.elf"
    guest(ROOT / "apps/tools/uname.c", payload)
    data = payload.read_bytes()
    blob, offset = package(data)
    archive = work / "machine-1.0-1-i386.pkg.tar"
    archive.write_bytes(blob)
    transport(work, carrier, blob, fixture=True, offset=offset, size=len(data))
    codec = zlib.compressobj(level=9, wbits=31)
    packed = codec.compress(blob) + codec.flush()
    compressed = work / (archive.name + ".gz")
    compressed.write_bytes(packed)
    # Only gzip bytes are carried to the target. The plain carrier is a
    # separate verifier that is sent after installation has finished.
    gz_guest = work / "pm_deliver_gzip.elf"
    transport(work, gz_guest, packed, fixture=True)
    if data in gz_guest.read_bytes() or zlib.decompress(packed, 31) != blob:
        raise ValueError("invalid compressed package fixture")
    for item in payload, archive, carrier, compressed, gz_guest:
        publish(item)


if __name__ == "__main__":
    main()
