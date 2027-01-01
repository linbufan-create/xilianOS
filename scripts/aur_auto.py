# SPDX-License-Identifier: GPL-3.0-only
"""Recipe-free, opt-in cross-build of trusted, self-contained AUR C sources."""
from argparse import Namespace
from dataclasses import asdict, dataclass
import gzip
import hashlib
from io import BytesIO
import json
from pathlib import Path
import re
import tarfile
from urllib.request import urlopen
import zlib

import aur_targets as targets
import pacman_demo as pm
import xos_cc as cc

LIMIT = 2 * 1024 * 1024
XZ_MEMORY = 32 * 1024 * 1024
ARCHIVE_FORMATS = {
    ".tar.gz": ".tar.gz", ".tgz": ".tar.gz",
    ".tar.xz": ".tar.xz", ".txz": ".tar.xz",
    ".tar.bz2": ".tar.bz2", ".tbz2": ".tar.bz2",
}
DIGESTS = ("sha256", "sha384", "sha512")
FIELDS = {"pkgbase", "pkgname", "pkgver", "pkgrel", "pkgdesc", "url", "arch", "license",
          "depends", "makedepends", "source", *(alg + "sums" for alg in DIGESTS)}
GITHUB = re.compile(r"https://github\.com/([\w.-]+/[\w.-]+)/archive/(?:refs/tags/)?"
                    r"([\w.+-]+?)(?:/[\w.+-]+)?\.tar\.gz", re.ASCII)


def component(value):
    if (not re.fullmatch(r"[a-zA-Z0-9_+.-]{1,96}", value) or value.endswith(".")
            or value.startswith("-") or value in (".", "..")
            or re.fullmatch(r"con|prn|aux|nul|com\d|lpt\d", value.split(".")[0], re.I)):
        raise ValueError(f"unsupported source path component: {value!r}")
    return value


def validate_name(name):
    component(name)
    if not re.fullmatch(r"[a-z0-9][a-z0-9._+-]{0,22}", name) or name == "pacman":
        raise ValueError("expected a non-reserved XilianOS package name (1-23 characters)")


def plan(name, fields, *, resolve=False):
    validate_name(name)
    extra = set(fields) - FIELDS
    if extra:
        raise ValueError("requires a reviewed recipe for: " + ", ".join(sorted(extra)))
    if fields.get("pkgname") != [name] or fields.get("pkgbase") != [name]:
        raise ValueError("expected one matching pkgbase and pkgname")
    if any(len(fields.get(k, ())) != 1 for k in ("pkgver", "pkgrel", "pkgdesc")):
        raise ValueError("expected one version, release and description")
    version = fields["pkgver"][0] + "-" + fields["pkgrel"][0]
    desc = fields["pkgdesc"][0]
    if len(version) > 23 or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._+]*-[0-9]+", version):
        raise ValueError("unsupported package version")
    if not re.fullmatch(r"[ -~]{1,127}", desc) or not fields.get("license"):
        raise ValueError("expected a short ASCII description and license metadata")
    if len(fields["license"]) > 8 or any(not re.fullmatch(r"[ -~]{1,96}", x) for x in fields["license"]):
        raise ValueError("expected short ASCII license identifiers")
    deps = set(fields.get("depends", [])) - {"glibc", "gcc-libs"}
    tools = set(fields.get("makedepends", [])) - targets.TOOLS
    if tools:
        raise ValueError("unsupported build dependencies: " + ", ".join(sorted(tools)))
    if deps and not resolve:
        raise ValueError("unavailable dependencies: " + ", ".join(sorted(deps)))
    # Reject impossible constraints before collecting any source bytes.
    for spec in sorted(deps):
        requirement(spec)
    entries = fields.get("source", [])
    hashes = {alg: fields[alg + "sums"] for alg in DIGESTS if alg + "sums" in fields}
    if not 1 <= len(entries) <= 32 or not hashes:
        raise ValueError("expected 1-32 sources with SHA256, SHA384 or SHA512")
    for alg, values in hashes.items():
        digits = hashlib.new(alg).digest_size * 2
        if len(values) != len(entries) or any(not re.fullmatch("[0-9a-fA-F]{%d}" % digits, v)
                                              for v in values):
            raise ValueError("missing, skipped or malformed " + alg + " checksum")
    return version, desc, entries, hashes


def decode_offline(data, suffix, limit):
    # Load only the codec required by this snapshot.
    if suffix == ".tar.xz":
        try:
            import lzma
        except ImportError as exc:
            raise ValueError("Python lzma support required for .tar.xz") from exc
        # Bound the decoder dictionary separately from the output size.
        decoder = lzma.LZMADecompressor(format=lzma.FORMAT_XZ, memlimit=XZ_MEMORY)
        invalid = lzma.LZMAError
    elif suffix == ".tar.bz2":
        try:
            import bz2
        except ImportError as exc:
            raise ValueError("Python bz2 support required for .tar.bz2") from exc
        decoder = bz2.BZ2Decompressor()
        invalid = OSError
    else:
        raise ValueError("unsupported archive format")
    try:
        raw = decoder.decompress(data, max_length=limit + 1)
    except invalid as exc:
        raise ValueError(f"invalid {suffix} source") from exc
    if len(raw) <= limit and (not decoder.eof or decoder.unused_data):
        raise ValueError(f"expected a single complete {suffix} stream")
    return raw


def archive(data, *, suffix=".tar.gz"):
    # Bound decompression before tarfile reads GNU long names or PAX headers.
    try:
        if suffix == ".tar.gz":
            with gzip.GzipFile(fileobj=BytesIO(data)) as stream:
                raw = stream.read(4 * LIMIT + 1)
        else:
            raw = decode_offline(data, suffix, 4 * LIMIT)
        if len(raw) > 4 * LIMIT:
            raise ValueError("expanded source archive exceeds 8 MiB")
        root = None
        with tarfile.open(fileobj=BytesIO(raw), mode="r:") as tar:
            for index, item in enumerate(tar):
                if index >= 1024:
                    raise ValueError("too many archive entries")
                parts = [component(s) for s in item.name.split("/")]
                root = root or parts[0]
                if parts[0] != root or len(parts) > 10:
                    raise ValueError("expected a single archive root and shallow paths")
                if item.isdir():
                    continue
                if (not item.isreg() or item.issparse() or not 0 <= item.size <= LIMIT
                        or len(parts) < 2):
                    raise ValueError(f"expected bounded regular source file: {item.name}")
                if supported(parts[-1]):
                    yield "/".join(parts[1:]), tar.extractfile(item).read()
    except (tarfile.TarError, EOFError, gzip.BadGzipFile, zlib.error) as exc:
        raise ValueError(f"invalid {suffix} source") from exc


def supported(filename):
    return (filename.endswith((".c", ".h")) or filename in targets.BUILD_FILES
            or filename in ("configure.ac", "configure.in") or notice(filename))


def notice(filename):
    return filename.upper().split(".")[0] in ("COPYING", "LICENSE", "LICENCE")


def collect(entries, hashes, read, online):
    files, inputs, names = {}, {}, set()
    requests = []
    for entry in entries:
        alias, _, url = entry.rpartition("::")
        remote = GITHUB.fullmatch(url)
        if remote:
            repo, tag = remote.groups()
            for part in [*repo.split("/"), tag]:
                component(part)
            filename = component(alias or url.rsplit("/", 1)[1])
        elif not online and re.fullmatch(r"https?://[a-zA-Z0-9.-]+/[a-zA-Z0-9./_+-]+", url):
            # Offline only. Never dereference this URL.
            filename = component(alias or url.rsplit("/", 1)[1])
        else:
            if alias:
                raise ValueError("aliases require a GitHub tag archive")
            filename = component(url)
        if filename.lower() in names:
            raise ValueError("duplicate source name")
        names.add(filename.lower())
        # Check the original spelling before choosing the decoder. Even
        # gzip shorthand is local only. Keep source names intact for replay.
        suffix = next((s for s in ARCHIVE_FORMATS if filename.endswith(s)), None)
        if online and suffix and suffix != ".tar.gz":
            raise ValueError(f"unsupported source: {filename} requires an offline snapshot")
        if not suffix and not supported(filename):
            raise ValueError(f"unsupported source: {filename}")
        requests.append((filename, remote, suffix))
    total = retained = 0
    for i, (filename, remote, suffix) in enumerate(requests):
        if remote and online:
            repo, tag = remote.groups()
            with urlopen(f"https://codeload.github.com/{repo}/tar.gz/refs/tags/{tag}", timeout=45) as f:
                data = f.read(LIMIT + 1)
        else:
            data = read(filename)
        total += len(data)
        if len(data) > LIMIT or total > 2 * LIMIT:
            raise ValueError("source size limit exceeded")
        for alg, sums in hashes.items():
            if hashlib.new(alg, data).hexdigest() != sums[i].lower():
                raise ValueError(f"{filename}: {alg} mismatch")
        inputs[filename] = data
        if suffix:
            members = archive(data, suffix=ARCHIVE_FORMATS[suffix])
        else:
            members = [(filename, data)]
        for path, content in members:
            key = path.lower()
            retained += len(content)
            if key in files:
                raise ValueError(f"duplicate source path: {path}")
            if len(files) >= 128 or retained > 4 * LIMIT:
                raise ValueError("exceeded 128 files or 8 MiB of source inputs")
            files[key] = (path, content)
    return inputs, dict(files.values())


@dataclass
class Project:
    name: str
    version: str
    description: str
    licenses: list[str]
    commit: str | None
    inputs: dict
    files: dict
    target: targets.Target
    dependencies: list[str]
    pin: str | None


def project(name, rev, fields, metadata, read, online, *, library=False, pin=None):
    # A legacy AUR digest is eligible only with our independent, exact
    # .SRCINFO + archive SHA-256 pins. Never trust MD5 or SHA1 alone.
    if pin:
        fields = fields.copy()
        if fields.get("sha256sums", [pin]) != [pin]:
            raise ValueError("conflicting archive pins")
        fields["sha256sums"] = [pin]
        for key in ("md5sums", "sha1sums"):
            fields.pop(key, None)
    version, description, entries, hashes = plan(name, fields, resolve=True)
    inputs, files = collect(entries, hashes, read, online)
    inputs[".SRCINFO"] = metadata
    target = targets.select(files, name, library, makedepends=fields.get("makedepends", ()))
    deps = [d for d in fields.get("depends", []) if d not in ("glibc", "gcc-libs")]
    return Project(name, version, description, fields["license"], rev, inputs, files, target, deps, pin)


def numeric_version(version):
    if not re.fullmatch(r"[0-9]+(?:\.[0-9]+)*(?:-[0-9]+)?", version):
        raise ValueError("ordered dependencies need dotted numeric versions")
    main, _, release = version.partition("-")
    return tuple(map(int, main.split("."))), int(release or 0)


def requirement(spec):
    m = re.fullmatch(r"([a-z0-9][a-z0-9._+-]{0,22})(?:(>=|<=|=|>|<)([a-zA-Z0-9._+-]{1,23}))?", spec)
    if not m:
        raise ValueError(f"unsupported dependency: {spec!r}")
    validate_name(m[1])
    if m[2] and m[2] != "=":
        numeric_version(m[3])
    return m.groups()


def satisfies(version, op, wanted):
    if not op:
        return True
    actual = version if "-" in wanted else version.rsplit("-", 1)[0]
    if op == "=":
        return actual == wanted

    a, b = numeric_version(actual), numeric_version(wanted)
    return {">": a > b, ">=": a >= b, "<": a < b, "<=": a <= b}[op]


def resolve(name, load):
    """One static instance per package. Recheck every edge, including diamonds."""
    done, active = {}, []

    def visit(key):
        if key in active:
            raise ValueError("dependency cycle: " + " -> ".join(active + [key]))
        if key in done:
            return done[key]
        if len(active) >= 6 or len(active) + len(done) >= 12:
            raise ValueError("dependency graph exceeds 6 levels or 12 packages")
        active.append(key)
        pkg = load(key, key != name)
        libraries = set()
        for spec in pkg.dependencies:
            dep, op, wanted = requirement(spec)
            linked = visit(dep)
            if not satisfies(linked.version, op, wanted):
                raise ValueError(f"{key} needs {spec}, found {linked.version}")
            libraries.update((dep, dep.removeprefix("lib")))
        missing = set(pkg.target.links) - libraries - {"c"}
        if missing:
            raise ValueError(f"{key}: undeclared libraries: {sorted(missing)}")
        active.pop()
        done[key] = pkg
        return pkg

    visit(name)
    return done


def materialize(work, projects, name):
    out = work / "output"
    headers, sources, flags = {}, [], {}
    notices, licenses, records = [], [], []
    for key, pkg in projects.items():
        root = work / "sources" / key
        originals = out / "inputs"
        if key != name:
            originals = originals / "deps" / key
        originals.mkdir(parents=True, exist_ok=True)
        for path, content in pkg.inputs.items():
            (originals / path).write_bytes(content)
        for path, content in pkg.files.items():
            target = root / path
            target.parent.mkdir(parents=True, exist_ok=True)
            with target.open("xb") as f:
                f.write(content)
            if notice(Path(path).name):
                notices.append(content)
        includes = [root / p for p in pkg.target.includes]
        if any(not p.is_dir() for p in includes):
            raise ValueError(f"{key}: missing include directory")
        includes.extend(p for p in (root / "include", root, root / "src") if p.is_dir())
        for spec in pkg.dependencies:
            includes.extend(headers[requirement(spec)[0]])
        headers[key] = list(dict.fromkeys(includes))
        options = ["-I" + str(p) for p in headers[key]] + ["-D" + d for d in pkg.target.defines]
        if pkg.target.config is not None:
            with (root / "xos_autoconf.h").open("x", encoding="ascii") as f:
                f.write(pkg.target.config)
            options.insert(0, "-I" + str(root))
            options.append("-DXOS_AC_CONFIG=1")
        for path in pkg.target.units:
            unit = root / path
            sources.append(unit)
            flags[unit.resolve()] = options
            header = re.match(rb"\s*(/\*.*?\*/)", pkg.files[path], re.S)
            if header and b"copyright" in header[1].lower():
                notices.append(header[1])
        licenses.extend(pkg.licenses)
        records.append(dict(name=key, version=pkg.version, commit=pkg.commit, license=pkg.licenses,
                            depends=pkg.dependencies, target=asdict(pkg.target), archive_pin=pkg.pin))
    licenses = list(dict.fromkeys(licenses))
    if len(sources) > 64 or len(licenses) > 12:
        raise ValueError("combined build too large")
    retain = []
    if notices:
        data = b"\n".join(dict.fromkeys(notices))
        if len(data) > 65536:
            raise ValueError("large notices require a reviewed package")
        retain.append("xos_auto_notices")
        unit = work / "notices.c"
        unit.write_text("const unsigned char xos_auto_notices[] = {" +
                        ",".join(map(str, data)) + ",0};\n", encoding="ascii")
        sources.append(unit)
    return sources, flags, retain, licenses, records


def build(work, name, load):
    projects = resolve(name, load)
    pkg = projects[name]
    out = work / "output"
    sources, flags, retain, licenses, records = materialize(work, projects, name)
    profile = cc.ROOT / "ports/aur/auto"
    sources.append(profile / "libc.c")
    sources.append(profile / "posix.c")
    elf = out / (name + ".elf")
    args = Namespace(output=elf, sources=sources, I=[], D=[], retain=retain,
                     freestanding=False, Werror=False)
    lowered = cc.build(args, work, profile=profile / "include", unit_flags=flags, wrap_main=True)
    if elf.stat().st_size > 98304:
        raise ValueError("program exceeds the 96 KiB pacman file limit")
    blob, offsets = pm.package(name, pkg.description, {"bin/" + name: elf.read_bytes()},
                               version=pkg.version, licenses=licenses)
    package = out / f"{name}-{pkg.version}-i386.pkg.tar"
    package.write_bytes(blob)
    carrier = work / f"pm_{name}.elf"
    pm.transport(carrier, blob, fixture=True, offsets=offsets)
    cc.audit(carrier)
    carrier.rename(out / carrier.name)
    manifest = dict(name=name, version=pkg.version, commit=pkg.commit, license=licenses,
                    units=pkg.target.units, projects=records, lowered=lowered, sha256={
                        p.relative_to(out).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
                        for p in sorted(out.rglob("*")) if p.is_file()})
    (out / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="ascii")
    dest = cc.BUILD / "auto" / name
    if dest.resolve() != dest:
        raise ValueError("auto output directory must not be redirected")
    dest.mkdir(parents=True, exist_ok=True)
    result = out.rename(dest / (pkg.version + "-" + work.name.removeprefix("obj_auto_")))
    print("Automatic package:", result, flush=True)
    return result
