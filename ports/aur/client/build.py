# SPDX-License-Identifier: GPL-3.0-only
"""Build a native xaur client and an optional checked local source courier."""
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
from aur_source import guest_dependencies, project_archive
import prepare_tinf
import xaur


def compile_program(work, name, sources, *flags):
    subprocess.run([sys.executable, "-B", ROOT / "scripts/xos_cc.py", "-Werror",
                    *flags, "-o", work / name, *sources], check=True)


def client(work, mirrors=()):
    tinf = prepare_tinf.prepare(work, BUILD / prepare_tinf.CACHE)
    license_data = (tinf / "LICENSE").read_bytes()
    unit = work / "license.c"
    unit.write_text("const unsigned char tinf_notice[] = {" +
                    ",".join(map(str, license_data)) + ",0};\n", encoding="ascii")
    sources = [HERE / "client.c", HERE / "extract.c", unit]
    sources += [tinf / name for name in ("crc32.c", "tinfgzip.c", "tinflate.c")]
    sources.extend([HERE / "sync.c", HERE.parent / "guest/xmakepkg.c", ROOT / "kernel/elf32.c"])
    flags = ["-I", work, "-I", tinf, "-D", "XOS_XAUR=1", "--retain", "tinf_notice"]
    if mirrors:
        sys.path.insert(0, str(HERE.parent / "network"))
        from mirror import client_sources
        sources.extend(client_sources(work, mirrors))
        flags += ["-D", "XAUR_NETWORK=1"]
    compile_program(work, "xaur.elf", sources, *flags)


def checked_packages(directory):
    """Recheck source bytes recorded by xaur --auto. Ignore ELF and host packages."""
    manifest = json.loads(xaur.cached(directory / "manifest.json", 262144))
    root = manifest["name"]
    aur_auto.validate_name(root)
    records = manifest.get("projects", [{"name": root}])
    if not 1 <= len(records) <= 12 or records[-1]["name"] != root:
        raise ValueError("unexpected source project count or order")
    for record in records:
        name = record["name"]
        aur_auto.validate_name(name)
        base = directory / "inputs"
        if name != root:
            base = base / "deps" / name

        def read(entry):
            path = base / entry
            data = xaur.cached(path, xaur.MAX_ARCHIVE)
            if sha256(data).hexdigest() != manifest["sha256"][path.relative_to(directory).as_posix()]:
                raise ValueError("source manifest mismatch: " + entry)
            return data

        metadata = read(".SRCINFO")
        fields = xaur.metadata(name, metadata)
        guest_dependencies(fields)
        pin = None
        port = xaur.PORTS.get(name)
        if (port and not port.git_commit and fields.get("source") == [port.source]
                and sha256(metadata).hexdigest() == port.digests[".SRCINFO"]):
            pin = port.digests[port.archive]
        project = aur_auto.project(name, None, fields, metadata, read, False, library=name != root, pin=pin)
        yield name, metadata, project_archive(name, project.files, project.target)


def courier(work, packages):
    entries = []
    names = set()
    def add(path, data):
        entries.append((path, data))
    for name, metadata, archive in packages:
        aur_auto.validate_name(name)
        if (name in names or not 1 <= len(metadata) <= 8192 or not 1 <= len(archive) <= 96 * 1024):
            raise ValueError("duplicate or oversized source snapshot")
        names.add(name)
        add("/ram/aur/" + name, None)
        add("/ram/aur/" + name + "/.SRCINFO", metadata)
        add("/ram/aur/" + name + "/src.tar.gz", archive)
    if len(names) > 12:
        raise ValueError("too many snapshots")
    files = [("/ram/xaur", (work / "xaur.elf").read_bytes()), *entries]
    if sum(len(data) for _, data in files if data) > 384 * 1024:
        raise ValueError("staging exceeds 384 KiB")
    with (work / "entries.h").open("x", encoding="ascii", newline="\n") as out:
        for i, (_, data) in enumerate(files):
            if data:
                out.write(f"static const unsigned char blob{i}[] = {{\n")
                for j in range(0, len(data), 32):
                    out.write(",".join(map(str, data[j:j+32])) + ",\n")
                out.write("};\n")
        out.write("static const struct entry entries[] = {\n")
        for i, (path, data) in enumerate(files):
            content = f"blob{i}, sizeof blob{i}" if data else "NULL, 0"
            out.write(f'  {{"{path}", {content}}},\n')
        out.write("};\n")
    compile_program(work, "stage.elf", [HERE / "stage.c"], "-I", work)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--stage", type=Path, nargs="+", help="trusted xaur --auto output directories")
    source.add_argument("--fetch", metavar="BASE", help="stage just the source, without a host package build")
    network = parser.add_mutually_exclusive_group()
    network.add_argument("--sync", nargs="+", metavar="BASE",
                         help="prepare source mirrors for roots and their AUR dependencies")
    parser.add_argument("--host", help="private IPv4 address for --sync")
    parser.add_argument("--port", type=int, help="mirror port (default 8080)")
    parser.add_argument("--repo", type=Path, help="offline --sync BASE directories under this root")
    network.add_argument("--mirrors", type=Path, nargs="+",
                        help="pinned mirror directories for on-demand guest downloads")
    parser.add_argument("--snapshot", type=Path, help="offline Git repo or files for --fetch")
    args = parser.parse_args()
    BUILD.mkdir(exist_ok=True)
    if args.snapshot and not args.fetch:
        parser.error("--snapshot needs --fetch")
    if args.sync and (not args.host or args.fetch or args.stage):
        parser.error("--sync requires --host and cannot be combined with --fetch or --stage")
    if not args.sync and (args.host or args.repo or args.port is not None):
        parser.error("--host, --port and --repo require --sync")
    if args.fetch:
        sys.path.insert(0, str(HERE.parent / "network"))
        from mirror import fetch
        manifest, body = fetch(args.fetch, args.snapshot)
        offset = manifest["metadata_bytes"]
        packages = [(args.fetch, body[:offset], body[offset:])]
        print("Source:", json.dumps(manifest, sort_keys=True))
    else:
        packages = (pkg for path in args.stage or [] for pkg in checked_packages(path.resolve(strict=True)))
    work = Path(tempfile.mkdtemp(dir=BUILD, prefix="obj_xaur_"))
    if args.sync:
        sys.path.insert(0, str(HERE.parent / "network"))
        from mirror import prepare_tree
        pins = work / "pins"
        pins.mkdir()
        args.mirrors = prepare_tree(pins, args.sync, args.host,
                                    args.port if args.port is not None else 8080, args.repo)
        print("Source pins:", *(path.name for path in args.mirrors))
    client(work, args.mirrors)
    courier(work, packages)
    print("Native client directory:", work)
