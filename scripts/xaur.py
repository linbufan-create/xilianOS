# SPDX-License-Identifier: GPL-3.0-only
"""Inspect AUR metadata or cross-build a reviewed i386 port on the host."""
import argparse
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import re
import subprocess
import tarfile
import tempfile
from urllib.request import urlopen

import makepkg_xos as xos

REVISION = "5ebfec0b8e0923aa40f058d64bb7d2c49f428221"
SOURCE = "https://ftp.gnu.org/gnu/hello/hello-2.12.3.tar.gz"
ARCHIVE = "hello-2.12.3.tar.gz"
# Review all inputs independently. The original AUR recipe offers only MD5.
DIGESTS = {
    ".SRCINFO": "ab9b7eb8d483828fcdd91be6613c1f3db19a707bc27abe93d11a23046678f48c",
    "PKGBUILD": "819348ce23d7b75aefa80ada610a29abdc9ba07e4ff0288ea74f0e0281f8ac0c",
    ARCHIVE: "0d5f60154382fee10b114a1c34e785d8b1f492073ae2d3a6f7b147687b366aa0",
    "hello.c": "c1cc8989d3fc7b3cc97fca71278b1097b035b755607ea7629753d7a57f107252",
    "COPYING": "3972dc9744f6499f0f9b2dbf76696f2ae7ad8af9b23dde66d6af86c9dfb36986",
}


def verify(name, data):
    if sha256(data).hexdigest() != DIGESTS[name]:
        raise ValueError(f"Unexpected {name} SHA256; review the upstream change before building")
    return data


def metadata(name, data):
    fields = {}
    for line in data.decode("utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        key, sep, value = line.partition(" = ")
        if not sep or not value or not re.fullmatch("[a-z0-9_]+", key):
            raise ValueError("Malformed .SRCINFO")
        fields.setdefault(key, []).append(value)
    if fields.get("pkgbase") != [name] or not fields.get("pkgname"):
        raise ValueError("AUR package base mismatch")
    return fields


def inspect(name, directory):
    if not re.fullmatch(r"[a-z0-9+_][a-z0-9+_.-]{0,127}", name):
        raise ValueError("Expected an AUR package base")
    # The untrusted working tree, hooks and build commands are never needed.
    repo = directory / "repo"
    subprocess.run(["git", "-c", "http.version=HTTP/1.1", "clone", "--quiet",
                    "--no-checkout", "--single-branch", "--no-tags", "--depth=1",
                    f"https://aur.archlinux.org/{name}.git", repo], check=True, timeout=90)

    def git(*args):
        return subprocess.check_output(["git", "-C", repo, *args], timeout=20)

    rev = git("rev-parse", "--verify", "HEAD").decode("ascii").strip()
    files = {}
    for entry in (".SRCINFO", "PKGBUILD"):
        key = rev + ":" + entry
        if git("cat-file", "-t", key) != b"blob\n" or int(git("cat-file", "-s", key)) > 262144:
            raise ValueError("Expected small package metadata files")
        files[entry] = git("cat-file", "blob", key)
    return rev, files


def report(name, rev, files):
    fields = metadata(name, files[".SRCINFO"])
    # Flattened overview only. Do not interpret any dependency or shell syntax.
    result = {key: fields[key] for key in ("pkgbase", "pkgname", "pkgver", "pkgrel", "pkgdesc",
                                         "arch", "license", "depends", "makedepends") if key in fields}
    result["commit"] = rev
    result["reviewed_port"] = (name == "hello" and rev == REVISION and all(
        sha256(files[k]).hexdigest() == DIGESTS[k] for k in (".SRCINFO", "PKGBUILD")))
    print(json.dumps(result, ensure_ascii=True, indent=2), flush=True)
    return result["reviewed_port"]


def prepare(cache, offline):
    if offline:
        files = {k: (cache / k).read_bytes() for k in (".SRCINFO", "PKGBUILD", ARCHIVE)}
        rev = (cache / "commit").read_text(encoding="ascii").strip()
    else:
        with tempfile.TemporaryDirectory(dir=xos.BUILD, prefix="obj_aur_") as directory:
            rev, files = inspect("hello", Path(directory))
    if not report("hello", rev, files):
        raise ValueError("Unreviewed AUR hello revision or recipe")
    fields = metadata("hello", files[".SRCINFO"])
    if (fields["source"] != [SOURCE] or fields["pkgname"] != ["hello"] or
            fields["pkgver"] != ["2.12.3"] or fields["pkgrel"] != ["1"] or
            fields["pkgdesc"] != [xos.HELLO.description] or "i686" not in fields["arch"]):
        raise ValueError("AUR metadata and local recipe disagree")
    if not offline:
        with urlopen(SOURCE, timeout=60) as download:
            if not download.geturl().startswith("https://"):
                raise ValueError("Expected an HTTPS download")
            files[ARCHIVE] = download.read(2 * 1024 * 1024)
    with tarfile.open(fileobj=BytesIO(verify(ARCHIVE, files[ARCHIVE])), mode="r:gz") as tar:
        for filename in ("src/hello.c", "COPYING"):
            item = tar.getmember("hello-2.12.3/" + filename)
            if not item.isreg():
                raise ValueError("Expected regular GNU source files")
            key = Path(filename).name
            files[key] = verify(key, tar.extractfile(item).read())
    cache.mkdir(parents=True, exist_ok=True)
    files["commit"] = (rev + "\n").encode("ascii")
    for key, data in files.items():
        target = cache / key
        if target.resolve() != target:
            raise ValueError("Redirected AUR cache entry")
        if target.exists():
            if target.read_bytes() != data:
                raise ValueError(f"Cache conflict in {target}")
        else:
            with target.open("xb") as handle:
                handle.write(data)
    print("Verified GNU Hello", DIGESTS[ARCHIVE], flush=True)
    return cache / "hello.c"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    op = parser.add_mutually_exclusive_group(required=True)
    op.add_argument("-Si", dest="info", metavar="BASE", help="show AUR metadata, never build")
    op.add_argument("-S", dest="build", choices=["hello"], help="build locally without installing")
    parser.add_argument("--offline", action="store_true", help="reuse pinned metadata and source")
    parser.add_argument("--fetch-only", action="store_true", help="verify and cache without compiling")
    parser.add_argument("--msys", type=Path, default=Path("C:/msys64"))
    args = parser.parse_args()
    cache = xos.BUILD / "aur" / REVISION
    if cache.resolve() != cache:
        parser.error("build directory must not be redirected")
    xos.BUILD.mkdir(exist_ok=True)
    if args.info is not None:
        if args.fetch_only or args.offline:
            parser.error("--fetch-only and --offline require -S")
        with tempfile.TemporaryDirectory(dir=xos.BUILD, prefix="obj_aur_") as directory:
            report(args.info, *inspect(args.info, Path(directory)))
        return
    source = prepare(cache, args.offline)
    if not args.fetch_only:
        xos.build(xos.HELLO, args.msys, source)


if __name__ == "__main__":
    main()
