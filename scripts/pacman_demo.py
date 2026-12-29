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


def package(name, description, files, *, version="1.0-1", deps=(), mode=0o755, licenses=()):
    total = sum(map(len, files.values()))
    info = (f"pkgname = {name}\npkgver = {version}\narch = i386\nsize = {total}\n"
            f"pkgdesc = {description}\nlicense = GPL3\n").encode()
    for license_id in licenses:
        if license_id != "GPL3":
            info += f"license = {license_id}\n".encode("ascii")
    for spec in deps:
        info += f"depend = {spec}\n".encode("ascii")
    output = BytesIO()
    with tarfile.open(fileobj=output, mode="w", format=tarfile.USTAR_FORMAT) as tar:
        for path, content in [(".PKGINFO", info), *files.items()]:
            entry = tarfile.TarInfo(path)
            entry.mode, entry.size = 0o644 if path == ".PKGINFO" else mode, len(content)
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


def build_package(work, name, stem, description, files, *, version="1.0-1", deps=(), mode=0o755):
    blob, offsets = package(name, description, files, version=version, deps=deps, mode=mode)
    archive = work / f"{name}-{version}-i386.pkg.tar"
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
    for item in archive, carrier, compressed, gz_guest:
        publish(item)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--client", action="store_true", help="package a second pacman for size tests")
    group.add_argument("--upgrade", action="store_true", help="build motd upgrades, a split data package and a conflict")
    group.add_argument("--motd", action="store_true", help="build motd plus its data dependency")
    group.add_argument("--chmod", action="store_true", help="package the numeric Linux chmod utility")
    group.add_argument("--tools", action="store_true", help="bundle echo, id, uname and wc")
    group.add_argument("--archive", type=Path, help="wrap a local .pkg.tar or .pkg.tar.gz for put")
    args = parser.parse_args()
    BUILD.mkdir(exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix="obj_pmdemo_", dir=BUILD))
    if args.client:
        client = (BUILD / "pacman.elf").read_bytes()
        if not 65536 < len(client) <= 98304:
            parser.error("expected a pacman build over 64 KiB and at most 96 KiB")
        build_package(work, "pmclient", "pm_pmclient", "Secondary pacman for payload tests",
                      {"bin/pmclient": client}, version="3.5.4-1")
        return
    if args.motd or args.upgrade:
        # 1.10 vs 1.9 exercises numeric version segments, not string ordering.
        build_package(work, "motd-data", "pm_motd_data", "Welcome text",
                      {"bin/motd.txt": b"Welcome to XilianOS, Cyrene!\n"}, version="1.10-1", mode=0o644)
        program = work / "motd.elf"
        guest(ROOT / "apps/tools/motd.c", program)
        build_package(work, "motd", "pm_motd", "Print the message of the day",
                      {"bin/motd": program.read_bytes()}, deps=("motd-data>=1.9",))
        if args.upgrade:
            build_package(work, "motd-data", "pm_data_next", "Welcome text and news",
                          {"bin/news.txt": b"The news file was installed by motd-data 1.11-1.\n",
                           "bin/motd.txt": b"Welcome back to XilianOS, Cyrene!\n"},
                          version="1.11-1", mode=0o644)
            source = work / "motd_next.c"
            source.write_text('#define MOTD_NEWS 1\n#include "tools/motd.c"\n', encoding="ascii")
            guest(source, work / "motd_next.elf")
            build_package(work, "motd", "pm_app_next", "Read the welcome text or news",
                          {"bin/motd": (work / "motd_next.elf").read_bytes()},
                          version="1.1-1", deps=("motd-data=1.11-1",))
            # The next release splits news out of motd-data. Upgrading
            # the old pair now pulls a third package into the transaction.
            build_package(work, "motd-news", "pm_split_news", "Separate news file",
                          {"bin/news.txt": b"News supplied by motd-news 1.0-1.\n"}, mode=0o644)
            build_package(work, "motd-data", "pm_split_data", "Welcome text with separate news",
                          {"bin/motd.txt": b"Welcome back to XilianOS, Cyrene!\n"},
                          version="1.12-1", mode=0o644, deps=("motd-news=1.0-1",))
            build_package(work, "motd", "pm_split_app", "Read messages from the split packages",
                          {"bin/motd": (work / "motd_next.elf").read_bytes()},
                          version="1.2-1", deps=("motd-data=1.12-1",))
            build_package(work, "motd-data", "pm_data_conflict", "No news file",
                          {"bin/motd.txt": b"This package cannot satisfy the pinned dependency.\n"},
                          version="2.0-1", mode=0o644)
        return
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
    if args.chmod:
        name, stem = "chmod", "pm_chmod"
        description = "Change RAMFS permissions with an octal mode"
        programs = ("chmod",)
    elif args.tools:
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
        # Keep the program distinct from the CHMOD.ELF syscall probe
        # even on a case-insensitive host filesystem.
        payload = work / ("chmod_tool.elf" if args.chmod else filename + ".elf")
        guest(ROOT / "apps/tools" / (item + ".c"), payload)
        files["bin/" + filename] = payload.read_bytes()
    build_package(work, name, stem, description, files)
    if not args.tools:
        publish(payload)


if __name__ == "__main__":
    main()
