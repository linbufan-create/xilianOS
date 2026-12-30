# SPDX-License-Identifier: GPL-3.0-only
"""Produce a pinned, source-only XilianOS ESP-AT download from AUR Git or a snapshot."""
import argparse
from hashlib import sha256
from ipaddress import IPv4Address, IPv4Network
import json
from pathlib import Path
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
BUILD = ROOT / "build"
sys.path[:0] = [str(ROOT / "scripts"), str(HERE.parent / "client")]
from aur_source import source_archive
import aur_auto
import xaur


def fetch(base, snapshot=None):
    """Use Git objects and verified source bytes. Never check out or run package scripts."""
    aur_auto.validate_name(base)
    with tempfile.TemporaryDirectory(prefix="obj_aur_fetch_", dir=BUILD) as tmp:
        rev = None
        if snapshot is None:
            repo = Path(tmp) / "repo"
            rev, files = xaur.inspect(base, Path(tmp))
            info = files[".SRCINFO"]
        else:
            repo = snapshot.resolve(strict=True)
            if (repo / ".git").exists():
                rev, files = xaur.git_metadata(repo)
                info = files[".SRCINFO"]
            else:
                info = xaur.cached(repo / ".SRCINFO", 8192)
        if len(info) > 8192 or any(c not in b"\r\n\t" and not 32 <= c <= 126 for c in info):
            raise ValueError("expected a short text .SRCINFO")
        fields = xaur.metadata(base, info)
        version, _, entries, hashes = aur_auto.plan(base, fields, resolve=True)

        def read(path):
            if rev:
                return xaur.git_blob(repo, rev, path, xaur.MAX_ARCHIVE)
            return xaur.cached(repo / path, xaur.MAX_ARCHIVE)

        inputs, sources = aur_auto.collect(entries, hashes, read, online=snapshot is None)
        if not any(name.endswith((".c", ".h")) for name in sources):
            raise ValueError("expected C source or header files")
        archive = source_archive(sources)
        body = info + archive
        manifest = dict(base=base, version=version, revision=rev, metadata_bytes=len(info),
                        archive_bytes=len(archive), sha256=sha256(body).hexdigest(),
                        upstream={p: sha256(v).hexdigest() for p, v in inputs.items()},
                        members=sorted(sources))
        return manifest, body


def endpoint(host, port):
    ip = IPv4Address(host)
    if not any(ip in IPv4Network(net) for net in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")):
        raise ValueError("a private LAN IPv4 address is required")
    if not 1 <= port <= 65535:
        raise ValueError("invalid mirror port")
    return f"{ip}:{port}"


def prepare(base, host, port, snapshot=None):
    server = endpoint(host, port)
    manifest, body = fetch(base, snapshot)
    result = Path(tempfile.mkdtemp(prefix="obj_aur_mirror_", dir=BUILD))
    public = result / "public"
    public.mkdir()
    (public / (base + ".bin")).write_bytes(body)
    manifest["mirror"] = server
    (result / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="ascii")
    request = f"GET /{base}.bin HTTP/1.0\r\nHost: {server}\r\nConnection: close\r\n\r\n"
    with (result / "pin.h").open("x", encoding="ascii") as out:
        out.write(f'#define BASE "{base}"\n')
        out.write(f'#define START "AT+CIPSTART=\\"TCP\\",\\"{host}\\",{port}"\n')
        out.write(f'#define REQUEST {json.dumps(request)}\n')
        out.write(f'#define SEND "AT+CIPSEND={len(request)}"\n')
        out.write(f'#define META_SIZE {manifest["metadata_bytes"]}u\n')
        out.write(f'#define BODY_SIZE {len(body)}u\n')
        pin = ",".join(str(x) for x in bytes.fromhex(manifest["sha256"]))
        out.write(f"static const unsigned char pin[32] = {{{pin}}};\n")
    subprocess.run([sys.executable, "-B", ROOT / "scripts/xos_cc.py", "-Werror", "-I", result,
                    "-o", result / "download.elf", HERE / "download.c", HERE / "digest.c"], check=True)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("base")
    parser.add_argument("--host", required=True, help="IPv4 address of your private mirror")
    parser.add_argument("--port", type=int, default=8080)
    parser.add_argument("--snapshot", type=Path, help="offline directory or trusted local Git clone")
    args = parser.parse_args()
    if BUILD.resolve() != BUILD:
        parser.error("build directory must not be redirected")
    BUILD.mkdir(exist_ok=True)
    try:
        print("Mirror directory:", prepare(args.base, args.host, args.port, args.snapshot))
    except (ValueError, OSError, subprocess.SubprocessError) as exc:
        parser.error(str(exc))
