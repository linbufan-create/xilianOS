# SPDX-License-Identifier: GPL-3.0-only
"""Produce a pinned, source-only XilianOS ESP-AT download from AUR Git or a snapshot."""
import argparse
from hashlib import sha256
from io import BytesIO
from ipaddress import IPv4Address, IPv4Network
import json
from pathlib import Path, PurePosixPath
import subprocess
import sys
import tarfile
import tempfile
from types import SimpleNamespace
from urllib.request import urlopen

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
BUILD = ROOT / "build"
# client/sync.c reserves two link arguments and four compile arguments.
MAX_SYNC_ARGS = 16
MAX_SYNC_UNITS = MAX_SYNC_ARGS - 2
# client/client.c collects source licenses across one -S invocation.
MAX_SYNC_LICENSES = 8
# kernel/ramfs.c includes the mount root in this limit.
MAX_RAMFS_NODES = 64
RAMFS_BLOCK_BYTES = 4096
MAX_RAMFS_BLOCKS = (640 * 1024) // RAMFS_BLOCK_BYTES
sys.path[:0] = [str(ROOT / "scripts"), str(HERE.parent / "client")]
from aur_source import project_archive
import aur_auto
import aur_targets
import xaur


def _plan(base, info):
    if not 1 <= len(info) <= 8192 or any(c not in b"\r\n\t" and not 32 <= c <= 126 for c in info):
        raise ValueError("expected a short text .SRCINFO")
    fields = xaur.metadata(base, info)
    port = xaur.PORTS.get(base)
    # The same independent catalog pins used by xaur --auto. No upstream
    # URL or legacy digest is enough on its own to select this exception.
    if (port and not port.git_commit and fields.get("source") == [port.source]
            and sha256(info).hexdigest() == port.digests[".SRCINFO"]):
        pin = port.digests[port.archive]
        if fields.get("sha256sums", [pin]) != [pin]:
            raise ValueError("conflicting archive pins")
        fields["sha256sums"] = [pin]
        for key in ("md5sums", "sha1sums"):
            fields.pop(key, None)
    else:
        port = None
    version, _, entries, hashes = aur_auto.plan(base, fields, resolve=True)
    deps = [d for d in fields.get("depends", []) if d not in ("glibc", "gcc-libs")]
    if len(deps) > 12:
        raise ValueError("too many xaur dependencies")
    for spec in deps:
        aur_auto.requirement(spec)
    return version, entries, hashes, port, fields.get("makedepends", ())


def ramfs_blocks(size):
    return (size + RAMFS_BLOCK_BYTES - 1) // RAMFS_BLOCK_BYTES


def fetch(base, snapshot=None, *, library=None):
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
        version, entries, hashes, port, makedepends = _plan(base, info)

        def read(path):
            if snapshot is None and port:
                with urlopen(port.download, timeout=45) as stream:
                    return stream.read(xaur.MAX_ARCHIVE + 1)
            if rev:
                return xaur.git_blob(repo, rev, path, xaur.MAX_ARCHIVE)
            if port and not (repo / path).exists():
                path = port.archive
            return xaur.cached(repo / path, xaur.MAX_ARCHIVE)

        inputs, sources = aur_auto.collect(entries, hashes, read, online=snapshot is None and not port)
        if not any(name.endswith((".c", ".h")) for name in sources):
            raise ValueError("expected C source or header files")
        target = None if library is None else aur_targets.select(
            sources, base, library, makedepends=makedepends)
        archive = project_archive(base, sources, target)
        with tarfile.open(fileobj=BytesIO(archive), mode="r:gz") as packed:
            members = packed.getnames()
            # .SRCINFO and src.tar.gz remain cached while the entire final
            # archive is extracted, including generated config.h and plans.
            blocks = ramfs_blocks(len(info)) + ramfs_blocks(len(archive))
            blocks += sum(ramfs_blocks(item.size) for item in packed.getmembers() if item.isfile())
            plan = []
            if target is not None and ".xaur-plan" in members:
                plan = packed.extractfile(".xaur-plan").read().splitlines()
        body = info + archive
        manifest = dict(base=base, version=version, revision=rev, metadata_bytes=len(info),
                        archive_bytes=len(archive), sha256=sha256(body).hexdigest(),
                        upstream={p: sha256(v).hexdigest() for p, v in inputs.items()},
                        members=members, source_blocks=blocks)
        if target is not None:
            manifest["links"] = target.links
            manifest["units"] = target.units
            # Count the emitted plan, including generated config.h settings.
            # The guest always adds the base directory and deduplicates -I.
            manifest["include_count"] = 1 + len({line for line in plan if line.startswith(b"I ")})
            manifest["define_count"] = sum(line.startswith(b"D ") for line in plan)
        if port:
            manifest["reviewed_sha256"] = port.digests[port.archive]
        return manifest, body


def endpoint(host, port):
    ip = IPv4Address(host)
    if not any(ip in IPv4Network(net) for net in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")):
        raise ValueError("a private LAN IPv4 address is required")
    if not 1 <= port <= 65535:
        raise ValueError("invalid mirror port")
    return f"{ip}:{port}"


def checked_pin(directory):
    """Re-read a reviewed mirror. No C tokens or paths come from unchecked JSON."""
    directory = Path(directory).resolve(strict=True)
    data = json.loads(xaur.cached(directory / "manifest.json", 65536))
    strings = ("base", "mirror", "sha256", "version")
    if not isinstance(data, dict) or any(not isinstance(data.get(k), str) for k in strings):
        raise ValueError("expected mirror name, endpoint, hash and version")
    base = data["base"]
    aur_auto.validate_name(base)
    host, _, raw = data["mirror"].partition(":")
    if not raw.isascii() or not raw.isdecimal() or len(raw) > 5 or endpoint(host, int(raw)) != data["mirror"]:
        raise ValueError("invalid mirror endpoint")
    meta, size = data.get("metadata_bytes"), data.get("archive_bytes")
    if (type(meta) is not int or not 1 <= meta <= 8192 or
            type(size) is not int or not 18 <= size <= 96 * 1024):
        raise ValueError("invalid mirror lengths")
    body = xaur.cached(directory / "public" / (base + ".bin"), meta + size)
    if len(body) != meta + size or sha256(body).hexdigest() != data["sha256"]:
        raise ValueError("mirror body mismatch")
    if _plan(base, body[:meta])[0] != data["version"] or body[meta:meta+3] != b"\x1f\x8b\x08":
        raise ValueError("invalid mirror metadata or archive boundary")
    return data


def client_sources(work, mirrors):
    """Generate a table for one serial downloader. Do not include any payloads."""
    if not 1 <= len(mirrors) <= 12:
        raise ValueError("expected 1-12 xaur mirrors")
    records = [checked_pin(path) for path in mirrors]
    if len({item["base"] for item in records}) != len(records):
        raise ValueError("duplicate xaur mirror package")
    largest = max(item["metadata_bytes"] + item["archive_bytes"] for item in records)
    # A client can fetch several bases from one LAN server. Publish only
    # the pinned bodies, never source metadata paths, ELFs or build outputs.
    if len(records) != 1 or Path(mirrors[0]).resolve() != work.resolve():
        public = work / "public"
        public.mkdir()
        for path, item in zip(mirrors, records):
            name = item["base"] + ".bin"
            payload = xaur.cached(Path(path).resolve() / "public" / name, 104 * 1024)
            if sha256(payload).hexdigest() != item["sha256"]:
                raise ValueError("mirror body changed during build")
            with (public / name).open("xb") as target:
                target.write(payload)
    with (work / "aur_pins.h").open("x", encoding="ascii", newline="\n") as out:
        out.write(f"#define XAUR_MAX_BODY {largest}u\n")
        out.write("static const struct xaur_pin {\n"
                  "  const char *base, *start, *send, *request;\n"
                  "  unsigned meta, size;\n"
                  "  unsigned char digest[32];\n"
                  "} pins[] = {\n")
        for item in sorted(records, key=lambda record: record["base"]):
            base, server = item["base"], item["mirror"]
            host, port = server.split(":")
            start = f'AT+CIPSTART="TCP","{host}",{port}\r\n'
            request = f"GET /{base}.bin HTTP/1.0\r\nHost: {server}\r\nConnection: close\r\n\r\n"
            send = f"AT+CIPSEND={len(request)}\r\n"
            strings = ", ".join(map(json.dumps, (base, start, send, request)))
            digest = ",".join(map(str, bytes.fromhex(item["sha256"])))
            meta = item["metadata_bytes"]
            size = meta + item["archive_bytes"]
            out.write(f"  {{{strings}, {meta}u, {size}u, {{{digest}}}}},\n")
        out.write("};\n")
    return [HERE / "download.c", HERE / "digest.c"]


def write_snapshot(result, server, manifest, body):
    base = manifest["base"]
    public = result / "public"
    public.mkdir()
    (public / (base + ".bin")).write_bytes(body)
    manifest["mirror"] = server
    (result / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="ascii")


def sync_objects(packages, units):
    # Only a single package with one unit skips the intermediate objects.
    return 0 if packages == 1 and units == 1 else units


def sync_link_nodes(members, units):
    """Lower bound at link time, before sync.c removes objects and sources."""
    # Paths are relative to /ram. The common parent '.' is node zero.
    paths = {PurePosixPath(p) for p in ("bin/pacman", "xtcc", "xlib.o", ".xaur-build", "xprogram")}
    for base, files in members.items():
        cache = PurePosixPath("aur", base)
        paths.update((cache / ".SRCINFO", cache / "src.tar.gz"))
        paths.update(PurePosixPath("src", base, member) for member in files)
    directories = {parent for path in paths for parent in path.parents}
    return len(paths | directories) + sync_objects(len(members), units)


def check_sync_limits(root, graph):
    # One link per root. A shared library contributes its sources only once.
    count = sum(len(pkg.target.units) for pkg in graph.values())
    if count > MAX_SYNC_UNITS:
        raise ValueError(f"{root}: {count} C units exceed the xaur limit of {MAX_SYNC_UNITS}")

    licenses = {label.strip() for pkg in graph.values() for label in pkg.licenses}
    if len(licenses) > MAX_SYNC_LICENSES:
        raise ValueError(f"{root}: {len(licenses)} distinct licenses exceed the xaur limit "
                         f"of {MAX_SYNC_LICENSES}")

    # resolve() returns dependencies first. Headers are transitive, while
    # definitions are local to each package, including header-only libraries.
    visible = {}
    for base, pkg in graph.items():
        scope = {base}
        for spec in pkg.dependencies:
            scope.update(visible[aur_auto.requirement(spec)[0]])
        visible[base] = scope
        includes = sum(graph[name].include_count for name in scope)
        args = 4 + includes + pkg.define_count
        if args > MAX_SYNC_ARGS:
            raise ValueError(f"{root}: {base} needs {args} compiler arguments "
                             f"(includes={includes}, defines={pkg.define_count}), "
                             f"xaur limit is {MAX_SYNC_ARGS}")

    nodes = sync_link_nodes({base: pkg.members for base, pkg in graph.items()}, count)
    if nodes > MAX_RAMFS_NODES:
        raise ValueError(f"{root}: linking requires at least {nodes} RAMFS nodes, "
                         f"limit is {MAX_RAMFS_NODES}")

    # xtcc, xlib.o, pacman, xprogram and every object are nonempty at
    # link time. Their exact sizes depend on the installed SDK and inputs.
    blocks = 4 + sync_objects(len(graph), count) + sum(pkg.source_blocks for pkg in graph.values())
    if blocks > MAX_RAMFS_BLOCKS:
        raise ValueError(f"{root}: linking requires at least {blocks} RAMFS blocks, "
                         f"limit is {MAX_RAMFS_BLOCKS}")


def prepare_tree(work, roots, host, port, repo=None):
    """Build only source pins. Guest resolution starts afresh on each -S."""
    server = endpoint(host, port)
    pending = {}
    projects = {}

    def load(base, library):
        if base in projects:
            if projects[base][0] != library:
                raise ValueError("conflicting executable and library roots: " + base)
            return projects[base][1]
        if len(pending) >= 12:
            raise ValueError("expected at most 12 xaur mirrors")
        source = None
        if repo is not None:
            source = (repo / base).resolve(strict=True)
            if source.parent != repo.resolve(strict=True):
                raise ValueError("snapshot outside local repository")
        manifest, body = fetch(base, source, library=library)
        fields = xaur.metadata(base, body[:manifest["metadata_bytes"]])
        deps = [d for d in fields.get("depends", []) if d not in ("glibc", "gcc-libs")]
        target = SimpleNamespace(links=manifest["links"], units=manifest["units"])
        project = SimpleNamespace(version=manifest["version"], dependencies=deps, target=target,
                                  licenses=fields["license"],
                                  members=manifest["members"], source_blocks=manifest["source_blocks"],
                                  include_count=manifest["include_count"],
                                  define_count=manifest["define_count"])
        projects[base] = (library, project)
        pending[base] = (manifest, body)
        return project

    # Check all installation targets before fetching even the first root.
    # client.c reserves xaur at install time only, so it can be a library.
    roots = tuple(roots)
    for root in roots:
        aur_auto.validate_name(root)
        if root == "xaur":
            raise ValueError("xaur: reserved installation target for xaur -S")
    for root in roots:
        check_sync_limits(root, aur_auto.resolve(root, load))

    # Validate every graph before writing any pins. Preserve first-visit order.
    dirs = []
    for base, (manifest, body) in pending.items():
        result = work / base
        result.mkdir()
        write_snapshot(result, server, manifest, body)
        dirs.append(result)
    return dirs


def prepare(base, host, port, snapshot=None):
    server = endpoint(host, port)
    manifest, body = fetch(base, snapshot)
    result = Path(tempfile.mkdtemp(prefix="obj_aur_mirror_", dir=BUILD))
    write_snapshot(result, server, manifest, body)
    sources = client_sources(result, [result])
    subprocess.run([sys.executable, "-B", ROOT / "scripts/xos_cc.py", "-Werror", "-I", result,
                    "-D", "XAUR_STANDALONE", "-o", result / "download.elf", *sources], check=True)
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
