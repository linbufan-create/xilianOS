# SPDX-License-Identifier: GPL-3.0-only
"""Recipe-free, opt-in cross-build of trusted, self-contained AUR C sources."""
from argparse import Namespace
import gzip
import hashlib
from io import BytesIO
import json
from pathlib import Path
import re
import tarfile
from urllib.request import urlopen
import zlib

import pacman_demo as pm
import xos_cc as cc

LIMIT = 2 * 1024 * 1024
DIGESTS = ("sha256", "sha384", "sha512")
FIELDS = {"pkgbase", "pkgname", "pkgver", "pkgrel", "pkgdesc", "url", "arch", "license",
          "depends", "source", *(alg + "sums" for alg in DIGESTS)}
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


def plan(name, fields):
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
    if deps:
        raise ValueError("unavailable dependencies: " + ", ".join(sorted(deps)))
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


def archive(data):
    # Bound decompression before tarfile reads GNU long names or PAX headers.
    try:
        with gzip.GzipFile(fileobj=BytesIO(data)) as stream:
            raw = stream.read(4 * LIMIT + 1)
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
                    raise ValueError("expected bounded regular source files")
                if item.name.endswith((".c", ".h")) or notice(parts[-1]):
                    yield "/".join(parts[1:]), tar.extractfile(item).read()
    except (tarfile.TarError, EOFError, gzip.BadGzipFile, zlib.error) as exc:
        raise ValueError("invalid .tar.gz source") from exc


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
        else:
            if alias:
                raise ValueError("aliases require a GitHub tag archive")
            filename = component(url)
        if filename.lower() in names:
            raise ValueError("duplicate source name")
        names.add(filename.lower())
        if not filename.endswith((".tar.gz", ".h", ".c")) and not notice(filename):
            raise ValueError(f"unsupported source: {filename}")
        requests.append((filename, remote))
    total = 0
    for i, (filename, remote) in enumerate(requests):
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
        if filename.endswith(".tar.gz"):
            members = archive(data)
        else:
            members = [(filename, data)]
        for path, content in members:
            key = path.lower()
            if key in files or len(files) >= 128:
                raise ValueError("duplicate path or too many source files")
            files[key] = (path, content)
    return inputs, dict(files.values())


def build(work, name, rev, fields, metadata, read, online):
    version, description, entries, hashes = plan(name, fields)
    inputs, files = collect(entries, hashes, read, online)
    units = sorted(p for p in files if p.endswith(".c"))
    if not 1 <= len(units) <= 24 or any(Path(p).parent not in (Path("."), Path("src")) for p in units):
        raise ValueError("expected 1-24 C units in the root or src/ of one program")
    root = work / "sources"
    for path, content in files.items():
        target = root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("xb") as f:
            f.write(content)
    out = work / "output"
    originals = out / "inputs"
    originals.mkdir(parents=True)
    for path, content in {".SRCINFO": metadata, **inputs}.items():
        (originals / path).write_bytes(content)
    sources = [root / path for path in units]
    # Carry upstream notices into the standalone ELF as well as saving inputs.
    notices = [data for p, data in files.items() if notice(Path(p).name)]
    for path in units:
        header = re.match(rb"\s*(/\*.*?\*/)", files[path], re.S)
        if header and b"copyright" in header[1].lower():
            notices.append(header[1])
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
    elf = out / (name + ".elf")
    includes = [p for p in (root, root / "src", root / "include") if p.is_dir()]
    args = Namespace(output=elf, sources=sources, I=includes, D=[], retain=retain,
                     freestanding=False, Werror=False)
    lowered = cc.build(args, work, profile=cc.ROOT / "ports/aur/auto/include")
    if elf.stat().st_size > 98304:
        raise ValueError("program exceeds the 96 KiB pacman file limit")
    blob, offsets = pm.package(name, description, {"bin/" + name: elf.read_bytes()},
                               version=version, licenses=fields["license"])
    package = out / f"{name}-{version}-i386.pkg.tar"
    package.write_bytes(blob)
    carrier = work / f"pm_{name}.elf"
    pm.transport(carrier, blob, fixture=True, offsets=offsets)
    cc.audit(carrier)
    carrier.rename(out / carrier.name)
    manifest = dict(name=name, version=version, commit=rev, license=fields["license"],
                    units=units, lowered=lowered, sha256={
                        p.relative_to(out).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
                        for p in sorted(out.rglob("*")) if p.is_file()})
    (out / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="ascii")
    # Publish the complete set together, never replacing a reviewed or prior build.
    dest = cc.BUILD / "auto" / name
    if dest.resolve() != dest:
        raise ValueError("auto output directory must not be redirected")
    dest.mkdir(parents=True, exist_ok=True)
    result = out.rename(dest / (version + "-" + work.name.removeprefix("obj_auto_")))
    print("Automatic package:", result)
    return result
