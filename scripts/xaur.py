# SPDX-License-Identifier: GPL-3.0-only
"""Inspect AUR metadata or cross-build a reviewed port or simple C package on the host."""
import argparse
from dataclasses import dataclass
from hashlib import sha256, sha512
from io import BytesIO
import json
from pathlib import Path
import re
import subprocess
import tarfile
import tempfile
from urllib.request import urlopen

import aur_repo
import makepkg_xos as xos


@dataclass(frozen=True)
class Port:
    recipe: xos.Recipe
    revision: str
    source: str
    download: str
    arch: str
    members: tuple[str, ...]
    digests: dict[str, str]
    build_archive: bool = False
    # A reviewed VCS package uses its published -git base but installs
    # the name in provides. Never resolve a moving Git branch at build time.
    git_commit: str = ""
    # Some release tags include the package name, e.g. bgrep-1.0.
    release_tag: str = ""

    @property
    def base(self):
        return self.recipe.name + ("-git" if self.git_commit else "")

    @property
    def archive_root(self):
        ref = self.git_commit or self.release_tag or self.recipe.version.rsplit("-", 1)[0]
        return self.recipe.name + "-" + ref

    @property
    def archive(self):
        if self.git_commit:
            return self.archive_root + ".tar.gz"
        return self.source.rsplit("/", 1)[-1]


# Pin every input independently of each AUR recipe and its choice of digest.
GNU = "https://ftp.gnu.org/gnu/hello/hello-2.12.3.tar.gz"
CSVQUOTE_COMMIT = "baf37fa4cccc656282551db4ea7ce4ec6b9c318e"
PORTS = {
    "bgrep": Port(xos.BGREP, "e3737d62670751b5b3d87131514f6b3eeb8dec9e",
                  "https://github.com/rsharo/bgrep/archive/bgrep-1.0.tar.gz",
                  "https://codeload.github.com/rsharo/bgrep/tar.gz/refs/tags/bgrep-1.0",
                  "i686", ("src/bgrep.c", "src/bgrep.h", "src/byte_pattern.c",
                           "src/print_output.c", "README.md"), {
        ".SRCINFO": "e648296f2c7ce27118e657c35f04d68cacd55f72a97a2516370c17c9cd436c0e",
        "PKGBUILD": "de34196fea1083d82c4715fd8b7f4e37c53a5ba34afc446658be6664146dc132",
        "bgrep-1.0.tar.gz": "ba5ddae672e84bf2d8ce91429a4ce8a5e3a154ee7e64d1016420f7dc7481ec0a",
        "bgrep.c": "32ff50d623de630d6db606b1deedba8c7b7980e70ea2ea86c1432f7ab3ba42fe",
        "bgrep.h": "b53d7f996f772cd65fdf26ef82692c11c13beeeabb950c9abdda94fba01a3da0",
        "byte_pattern.c": "d52a6d598dc93328cd4653f7291604eeed4d3ca453d31eaddb630ee24f538595",
        "print_output.c": "04b5f0e4597bf68c73c86ac6f01aa93a16e879f7852d5e01184d241f3523914d",
        "README.md": "8a3b1a8722a60ab726c0ac1d7b204f16476e5869f5236e2ad6ad640d7ae1b82e",
    }, build_archive=True, release_tag="bgrep-1.0"),
    "csvquote-git": Port(xos.CSVQUOTE, "91e4cc229cc1b2350cd5688012a634533c538533",
                         "csvquote-git::git+https://github.com/dbro/csvquote.git",
                         f"https://codeload.github.com/dbro/csvquote/tar.gz/{CSVQUOTE_COMMIT}",
                         "i686", ("csvquote.c", "dbg.h", "LICENSE.md"), {
        ".SRCINFO": "ece7c02c5d7d72824d14ad83cba657c3f70c84b4ef6cd5472279cefbcb62d4d4",
        "PKGBUILD": "eb86167bb54491dfdf74a15d30194e6ff08f754882313272b7f7d494fdb3f2c1",
        f"csvquote-{CSVQUOTE_COMMIT}.tar.gz": "ae588f4591ec59791054b7fd557ff7649654db92946968b019e0e454d607901f",
        "csvquote.c": "a723211bafd8ac545e4ce1ae72cc06118683466e17ba115cd367f99091a31a84",
        "dbg.h": "78e29973c4bb1873d3722c9e6f87882130170fe17ed9217d44e62275f1230ddc",
        "LICENSE.md": "80b20b52f1c5466d551b0646a7b3bc33d3832b7944f32858eccc48802bb05d93",
    }, git_commit=CSVQUOTE_COMMIT),
    "minised": Port(xos.MINISED, "bea88586546a2d036829c4b7724ad4e60cca7bd6",
                    "minised-1.16.tar.gz::https://dl.exactcode.de/oss/minised/minised-1.16.tar.gz",
                    "https://dl.exactcode.de/oss/minised/minised-1.16.tar.gz",
                    "x86_64", ("sedcomp.c", "sedexec.c", "sed.h", "LICENSE"), {
        ".SRCINFO": "72d0f27581abce6204f1617182d762e2f82ea82390307c120e2a3598a5c48e4a",
        "PKGBUILD": "0ecbb3e9841a624ff327b65ea8039e15df920b04abb38056227231681f20f284",
        "minised-1.16.tar.gz": "46e072d5d45c9fd3d5b268523501bbea0ad016232b2d3f366a7aad0b1e7b3f71",
        "sedcomp.c": "18706782e259058055d2cf9cab21a81000df93bf26d0600fc14096b8810ab16d",
        "sedexec.c": "7aaa6da093560969ba3f08e0cf17a97a73476effc2c1dae8ac8623e9f4ab77a1",
        "sed.h": "3ec7d410bc56e0f03fcb71e8156d4b7409fe68d5db1396533fe6747f225b9b53",
        "LICENSE": "37c538d88dec586750e4123cb9d38976ad5838c9507d2da34db04ec212b4c407",
    }, build_archive=True),
    "ddate": Port(xos.DDATE, "247e7574b2ecb651a06b0b9b137e57fc89bf8e54",
                  "ddate-0.2.2.tar.gz::https://github.com/bo0ts/ddate/archive/v0.2.2.tar.gz",
                  "https://codeload.github.com/bo0ts/ddate/tar.gz/v0.2.2",
                  "i686", ("ddate.c", "README.org"), {
        ".SRCINFO": "5c60b56fd13e9c255435ddbf6d4379a46b00cf7a50073740ae0dadc22d5caa77",
        "PKGBUILD": "47a146479049bff8b17b9829b5d0024424530c9e4c6387cd8cf2a29eec6ddea8",
        "v0.2.2.tar.gz": "d53c3f0af845045f39d6d633d295fd4efbe2a792fd0d04d25d44725d11c678ad",
        "ddate.c": "62bbbc20376043f03b6ef67cc4d80f944c53ebd5e47bd9e929aea7fcbd7d23bd",
        "README.org": "45889796e54978d985cf313725fde87ee46a0f7af719adf7e4fb5f37a3fb814b",
    }),
    "fex": Port(xos.FEX, "73f5d045162bc4d38054923f0b561dea37f87b8e",
                "https://github.com/jordansissel/fex/archive/v2.0.0.tar.gz",
                "https://codeload.github.com/jordansissel/fex/tar.gz/refs/tags/v2.0.0",
                "i686", ("fex.c", "fex.h", "LICENSE", "VERSION"), {
        ".SRCINFO": "11d097701b06040ffad38f161d83d166f2439d9c6d3ab2e42979a3db125a4fe2",
        "PKGBUILD": "80f887a24337003b6246d26dde7dbb60a2d0bb9a3435fc982c0d17427566537b",
        "v2.0.0.tar.gz": "b023711ddab9e656c077921c94d4346e21ab60d8c6d80b00191f3d581f4dfd7c",
        "fex.c": "e5c53e6ec314e7b6e1cb2f6e9c79751cca50032eaecb94b8a65d80ee4da62945",
        "fex.h": "244a745ae34028da9c88415f133d42be6721a08840be9b2d23140c66212bfa1f",
        "LICENSE": "2550bced318d7d61ffdfdf7fe8e088183878c1335f14732ea2ef550ce4b30e0e",
        "VERSION": "f44cfd9cf11c22a66d4d46b98d549d4c371e51a52d70ba12f8dc0adf58af1273",
    }),
    "grepcidr": Port(xos.GREPCIDR, "eebb307fb2c9c20125ff604780a8421b999046df",
                     "http://www.pc-tools.net/files/unix/grepcidr-2.0.tar.gz",
                     "https://www.pc-tools.net/files/unix/grepcidr-2.0.tar.gz",
                     "i686", ("grepcidr.c", "COPYING"), {
        ".SRCINFO": "a6c4965dbe8946ed95ed0a86d817bc87b011f10d9c4053f553a88dcbc200d2bc",
        "PKGBUILD": "f739e612bcac0ba484cd3477eac0ab00905518d0084570e272805ef28637563a",
        "grepcidr-2.0.tar.gz": "61886a377dabf98797145c31f6ba95e6837b6786e70c932324b7d6176d50f7fb",
        "grepcidr.c": "437b694ac7048fd5f340aa06ea8b52b18533be5f703aca9122dd59ad7767ad30",
        "COPYING": "c8d47f38980adf051103a9286c7e5a4e221a7b2f19d4706bb4e26ebb076caae6",
    }),
    "hello": Port(xos.HELLO, "5ebfec0b8e0923aa40f058d64bb7d2c49f428221",
                  GNU, GNU, "i686", ("src/hello.c", "COPYING"), {
        ".SRCINFO": "ab9b7eb8d483828fcdd91be6613c1f3db19a707bc27abe93d11a23046678f48c",
        "PKGBUILD": "819348ce23d7b75aefa80ada610a29abdc9ba07e4ff0288ea74f0e0281f8ac0c",
        "hello-2.12.3.tar.gz": "0d5f60154382fee10b114a1c34e785d8b1f492073ae2d3a6f7b147687b366aa0",
        "hello.c": "c1cc8989d3fc7b3cc97fca71278b1097b035b755607ea7629753d7a57f107252",
        "COPYING": "3972dc9744f6499f0f9b2dbf76696f2ae7ad8af9b23dde66d6af86c9dfb36986",
    }),
    "hexd": Port(xos.HEXD, "cc1fd547b94758461254b26db7ae23e5e616ef29",
                 "hexd-1.1.0.tar.gz::https://github.com/FireyFly/hexd/archive/refs/tags/v1.1.0.tar.gz",
                 "https://codeload.github.com/FireyFly/hexd/tar.gz/refs/tags/v1.1.0",
                 "i686", ("hexd.c", "LICENSE"), {
        ".SRCINFO": "8b66e0bde0d48b93eec0677e47669ca0dc7070b50606da7cfe4c557ad7e7a763",
        "PKGBUILD": "8f304c754a7df47ed6792fc018e325caba30bc92d8a3a18a68abd7a3a873c8ce",
        "v1.1.0.tar.gz": "de0db7205c8eb0f170263aca27f5d48963855345bc79ba4842edd21a938d0326",
        "hexd.c": "983dcf5fd729bad33d90c9f611cbfdef441e6c77030a7439a6683b459fb9360c",
        "LICENSE": "1b4b574e7d002e2fa89f82922b59186fd8194cc4c2e75cc61448c6cffec74dd7",
    }),
    "qprint": Port(xos.QPRINT, "83c8a4b0f73ac923a415aaa603b2a1df02ef7e37",
                   "http://www.fourmilab.ch/webtools/qprint/qprint-1.1.tar.gz",
                   "https://www.fourmilab.ch/webtools/qprint/qprint-1.1.tar.gz",
                   "i686", ("qprint.c", "COPYING"), {
        ".SRCINFO": "1a739514e3546eee804636bb8b5487f0bd86793f540b531d98532d347c9f9cd3",
        "PKGBUILD": "37f4097cdcdafe7dd857bf8e854a93e19d605dce75fcd83799c215cfdf9ba53d",
        "qprint-1.1.tar.gz": "ffa9ca1d51c871fb3b56a4bf0165418348cf080f01ff7e59cd04511b9665019c",
        "qprint.c": "762f21af710c2f6e48dfb7d897d046f4d9b7b5fea6fd6d2086a495214049c09c",
        "COPYING": "3bd4089942977a357fed0d3c84b6ea877000c20c7c344c2feabf4b10db9f7495",
    }),
    "urlencode": Port(xos.URLENCODE, "28099e30bb94f7723f484492b08523ec6450c03f",
                      "https://github.com/AquilaIrreale/urlencode/archive/refs/tags/v1.6.0.tar.gz",
                      "https://codeload.github.com/AquilaIrreale/urlencode/tar.gz/refs/tags/v1.6.0",
                      "i686", ("src/main.c", "LICENSE"), {
        ".SRCINFO": "6edab6d96b3f4bd10ebe6538836bd684db0e24aa7098c2ec151667eefea7f77e",
        "PKGBUILD": "5d68fc85f2558675c46471d70b9e9fdf95151b7438d68e9f32ec96e61f87ef48",
        "v1.6.0.tar.gz": "485f53a4f219acd15f8f921837fb3238171c13758605158c408f98f88720755f",
        "urlencode.c": "2ca17298eb60f4970e5f809902cf68a672379ab1c2513f3459d06e96e40ec323",
        "LICENSE": "3972dc9744f6499f0f9b2dbf76696f2ae7ad8af9b23dde66d6af86c9dfb36986",
    }),
    "xdump": Port(xos.XDUMP, "728bf2d56679d862e8b227433e201f04e53c9c60",
                  "https://github.com/xfgusta/xdump/archive/v1.0.0/xdump-1.0.0.tar.gz",
                  "https://codeload.github.com/xfgusta/xdump/tar.gz/refs/tags/v1.0.0",
                  "x86_64", ("xdump.c", "LICENSE"), {
        ".SRCINFO": "fbaae74e0e35cc6e6b31bf3b56e4256c9264c5607d8fc591d9edea607aa036fa",
        "PKGBUILD": "68cdb29f068838c45fa39135c66ecc3c8c144f2c3e40bb485f7e7162d0885666",
        "xdump-1.0.0.tar.gz": "241a4b40a0d94d29f5c68258d16ee0ec2003cb0abb1a0f733bb7060c91e0b7bc",
        "xdump.c": "93106c3b4b7bb4f0608bd3308621eca30d8ab7c4c7883b23f54d3c7fe0309253",
        "LICENSE": "a26531ee3ee8f9e12415618e04293813c4f248e4f8bc759c6ae0fb89ec3560a8",
    }),
}


def verify(port, name, data):
    if sha256(data).hexdigest() != port.digests[name]:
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

    return git_metadata(repo)


def git_blob(repo, rev, entry, limit):
    def git(*args):
        return subprocess.check_output(["git", "-C", repo, *args], timeout=20)

    key = rev + ":" + entry
    if git("cat-file", "-t", key) != b"blob\n" or int(git("cat-file", "-s", key)) > limit:
        raise ValueError(f"Expected bounded Git blob: {entry}")
    return git("cat-file", "blob", key)


def git_metadata(repo):
    rev = subprocess.check_output(["git", "-C", repo, "rev-parse", "--verify", "HEAD"],
                                  timeout=20).decode("ascii").strip()
    return rev, {entry: git_blob(repo, rev, entry, 262144) for entry in (".SRCINFO", "PKGBUILD")}


def report(name, rev, files):
    fields = metadata(name, files[".SRCINFO"])
    # Flattened overview only. Do not interpret any dependency or shell syntax.
    result = {key: fields[key] for key in ("pkgbase", "pkgname", "pkgver", "pkgrel", "pkgdesc",
                                         "arch", "license", "depends", "makedepends") if key in fields}
    result["commit"] = rev
    port = PORTS.get(name)
    result["reviewed_port"] = (port is not None and rev == port.revision and all(
        sha256(files[k]).hexdigest() == port.digests[k] for k in (".SRCINFO", "PKGBUILD")))
    print(json.dumps(result, ensure_ascii=True, indent=2), flush=True)
    return result["reviewed_port"]


MAX_ARCHIVE = 2 * 1024 * 1024


def cached(path, limit):
    if path.resolve() != path or not path.is_file() or path.stat().st_size > limit:
        raise ValueError(f"Expected a bounded regular cache file: {path}")
    with path.open("rb") as f:
        data = f.read(limit + 1)
    if len(data) > limit:
        raise ValueError(f"Oversized cache file: {path}")
    return data


def prepare(port, cache, offline):
    name = port.base
    archive = port.archive
    version, release = port.recipe.version.rsplit("-", 1)
    if offline:
        files = {k: cached(cache / k, 262144) for k in (".SRCINFO", "PKGBUILD")}
        files[archive] = cached(cache / archive, MAX_ARCHIVE)
        rev = cached(cache / "commit", 64).decode("ascii").strip()
    else:
        with tempfile.TemporaryDirectory(dir=xos.BUILD, prefix="obj_aur_") as directory:
            rev, files = inspect(name, Path(directory))
    if not report(name, rev, files):
        raise ValueError(f"Unreviewed AUR {name} revision or recipe")
    fields = metadata(name, files[".SRCINFO"])
    if (fields["source"] != [port.source] or fields["pkgname"] != [name] or
            fields["pkgver"] != [version] or fields["pkgrel"] != [release] or
            fields["pkgdesc"] != [port.recipe.description] or port.arch not in fields["arch"]):
        raise ValueError("AUR metadata and local recipe disagree")
    if port.git_commit and (fields.get("provides") != [port.recipe.name] or
                            not re.fullmatch("[0-9a-f]{40}", port.git_commit) or
                            not port.download.endswith("/" + port.git_commit) or
                            not version.endswith("." + port.git_commit[:7])):
        raise ValueError("AUR VCS metadata and pinned snapshot disagree")
    if not offline:
        with urlopen(port.download, timeout=60) as download:
            if not download.geturl().startswith("https://"):
                raise ValueError("Expected an HTTPS download")
            files[archive] = download.read(MAX_ARCHIVE + 1)
    release_data = verify(port, archive, files[archive])
    if "sha256sums" in fields and fields["sha256sums"] != [sha256(release_data).hexdigest()]:
        raise ValueError("AUR SHA256 mismatch")
    if "sha512sums" in fields and fields["sha512sums"] != [sha512(release_data).hexdigest()]:
        raise ValueError("AUR SHA512 mismatch")
    with tarfile.open(fileobj=BytesIO(release_data), mode="r:gz") as tar:
        for filename in port.members:
            item = tar.getmember(f"{port.archive_root}/{filename}")
            if not item.isreg():
                raise ValueError("Expected regular upstream source files")
            key = Path(filename).name
            if not port.build_archive and filename == port.members[0]:
                key = port.recipe.name + ".c"
            files[key] = verify(port, key, tar.extractfile(item).read())
    cache.mkdir(parents=True, exist_ok=True)
    files["commit"] = (rev + "\n").encode("ascii")
    for key, data in files.items():
        target = cache / key
        if target.resolve() != target:
            raise ValueError("Redirected AUR cache entry")
        if target.exists():
            if cached(target, len(data)) != data:
                raise ValueError(f"Cache conflict in {target}")
        else:
            with target.open("xb") as handle:
                handle.write(data)
    print("Verified", name, port.digests[archive], flush=True)
    return cache / (archive if port.build_archive else port.recipe.name + ".c")


def automatic(name, snapshot=None, dep_root=None, fetch_deps=False):
    import aur_auto
    aur_auto.validate_name(name)
    if fetch_deps and (snapshot or dep_root):
        raise ValueError("--fetch-deps cannot be used with offline inputs")
    if dep_root is None and snapshot:
        dep_root = snapshot / "deps"

    def load(key, library):
        local = snapshot
        if library:
            local = dep_root / key if dep_root else None
            if not (fetch_deps or (local and local.is_dir())):
                raise ValueError(f"missing dependency {key}: supply --dep-root or use --fetch-deps online")
        rev = None
        if local is None:
            checkout = work / "git" / key
            checkout.mkdir(parents=True)
            rev, files = inspect(key, checkout)
            repo = checkout / "repo"
        else:
            repo = local.resolve(strict=True)
            if (repo / ".git").exists():
                rev, files = git_metadata(repo)
            else:
                files = {".SRCINFO": cached(repo / ".SRCINFO", 262144)}
        data = files[".SRCINFO"]
        fields = metadata(key, data)
        port = PORTS.get(key)
        pin = None
        if (port and not port.git_commit and fields.get("source") == [port.source]
                and sha256(data).hexdigest() == port.digests[".SRCINFO"]):
            pin = port.digests[port.archive]

        def read(entry):
            if local is None and pin:
                # The URL is pinned in our local catalog. Never follow a URL
                # supplied only by the snapshot for a non-GitHub download.
                with urlopen(port.download, timeout=45) as stream:
                    return stream.read(MAX_ARCHIVE + 1)
            if rev:
                return git_blob(repo, rev, entry, MAX_ARCHIVE)
            # Existing reviewed caches store the URL basename, before AUR aliasing.
            if pin and not (repo / entry).exists():
                entry = port.archive
            return cached(repo / entry, MAX_ARCHIVE)

        return aur_auto.project(key, rev, fields, data, read, local is None and not pin,
                                library=library, pin=pin)

    with tempfile.TemporaryDirectory(dir=xos.BUILD, prefix="obj_auto_") as directory:
        work = Path(directory)
        return aur_auto.build(work, name, load)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    op = parser.add_mutually_exclusive_group(required=True)
    op.add_argument("--auto", metavar="BASE", help="cross-build trusted simple C sources from .SRCINFO")
    parser.add_argument("--snapshot", type=Path, help="offline Git checkout or source directory for --auto")
    deps = parser.add_mutually_exclusive_group()
    deps.add_argument("--dep-root", type=Path, help="trusted library snapshots, one directory per base")
    deps.add_argument("--fetch-deps", action="store_true", help="allow recursive AUR source downloads")
    op.add_argument("-Si", dest="info", metavar="BASE", help="show AUR metadata, never build")
    op.add_argument("-S", dest="build", action="extend", nargs="+", choices=PORTS, help="build locally without installing")
    parser.add_argument("--offline", action="store_true", help="reuse pinned metadata and source")
    parser.add_argument("--fetch-only", action="store_true", help="verify and cache without compiling")
    parser.add_argument("--repo", action="store_true", help="bundle selected ports as build/pm_aur.elf")
    parser.add_argument("--inbox", choices=PORTS, nargs="+", action="append", metavar="BASE",
                        help="build separate pacman -U carriers outside the --repo catalog")
    parser.add_argument("--msys", type=Path, default=Path("C:/msys64"))
    args = parser.parse_args()
    if xos.BUILD.resolve() != xos.BUILD:
        parser.error("build directory must not be redirected")
    xos.BUILD.mkdir(exist_ok=True)
    if (args.snapshot or args.dep_root or args.fetch_deps) and args.auto is None:
        parser.error("snapshot and dependency options require --auto")
    if args.auto is not None:
        if args.fetch_only or args.offline or args.repo or args.inbox:
            parser.error("use --auto BASE [--snapshot DIR] by itself")
        try:
            automatic(args.auto, args.snapshot, args.dep_root, args.fetch_deps)
        except (ValueError, OSError, subprocess.SubprocessError) as exc:
            parser.error(f"automatic build failed: {exc}")
        return
    if args.info is not None:
        if args.fetch_only or args.offline or args.repo or args.inbox:
            parser.error("--fetch-only, --offline, --repo and --inbox require -S")
        with tempfile.TemporaryDirectory(dir=xos.BUILD, prefix="obj_aur_") as directory:
            report(args.info, *inspect(args.info, Path(directory)))
        return
    if args.fetch_only and args.repo:
        parser.error("--fetch-only cannot produce a repository")
    if args.repo and len(args.build) > aur_repo.MAX_PACKAGES:
        parser.error("at most eight catalog packages, use --inbox BASE ... for separate packages")
    if args.inbox and (not args.repo or len(args.inbox) != 1):
        parser.error("use --repo and one --inbox list of extra packages")
    extras = args.inbox[0] if args.inbox else []
    names = args.build + extras
    if len(set(names)) != len(names):
        parser.error("duplicate package")
    # Verify every release before launching any of the local builds.
    selected = {}
    for name in names:
        port = PORTS[name]
        cache = xos.BUILD / "aur" / port.revision
        if cache.resolve() != cache:
            parser.error("cache directory must not be redirected")
        selected[port.recipe] = prepare(port, cache, args.offline)
    if args.fetch_only:
        return
    for recipe, source in selected.items():
        xos.build(recipe, args.msys, source)
    if args.repo:
        aur_repo.build([PORTS[base].recipe for base in args.build])
        for base in extras:
            name = PORTS[base].recipe.name
            print(f"Separate inbox package: build/pm_{name}.elf (put, then pacman -U)")


if __name__ == "__main__":
    main()
