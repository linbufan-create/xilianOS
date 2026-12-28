# SPDX-License-Identifier: GPL-3.0-only
"""Check conversion of a makepkg archive without running its contents."""
from io import BytesIO
from pathlib import Path
import sys
import tarfile
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from makepkg_xos import TEXT, VERCMP, convert

PROGRAM = b"unchanged compiler output"
META = b"""pkgname = vercmp
pkgbase = vercmp
pkgver = 3.5.4-1
pkgdesc = Compare two package versions with libalpm
size = 25
arch = i386
license = GPL-3.0-only
xdata = pkgtype=pkg
"""


def archive(path, meta=META, program=PROGRAM, extra=None, link=False, files=None):
    with tarfile.open(path, "w") as tar:
        parts = [(".BUILDINFO", b"host info"), (".MTREE", b"host hashes"),
                 (".PKGINFO", meta), ("bin", b"")]
        parts.extend(files if files is not None else [("bin/vercmp", program)])
        if extra:
            parts.append((extra, b"extra"))
        for name, data in parts:
            entry = tarfile.TarInfo(name)
            if name == "bin":
                entry.type = tarfile.DIRTYPE
            elif link and name == "bin/vercmp":
                entry.type = tarfile.SYMTYPE
                entry.linkname = "other"
                data = b""
            entry.size = len(data)
            tar.addfile(entry, BytesIO(data))


def test(path):
    archive(path)
    blob, offsets = convert(path, VERCMP, {"bin/vercmp": PROGRAM})
    with tarfile.open(fileobj=BytesIO(blob), mode="r:") as output:
        assert output.getnames() == [".PKGINFO", "bin/vercmp"]
        entry = output.getmember("bin/vercmp")
        assert entry.mode == 0o755 and output.extractfile(entry).read() == PROGRAM
        assert offsets == [("bin/vercmp", entry.offset_data, len(PROGRAM))]
    for case in [
        dict(extra=".INSTALL"), dict(extra="bin/second"), dict(extra=".PKGINFO"),
        dict(link=True), dict(program=b"changed"), dict(program=b"x" * 65537),
        dict(meta=META + b"depend = bash\n"), dict(meta=META + b"pkgver = 4-1\n"),
        dict(meta=META.replace(b"i386", b"x86_64")), dict(meta=META.replace(b"25", b"24")),
        dict(meta=META.replace(b"pkgtype=pkg", b"pkgtype=debug")),
        dict(meta=META + b"#" * 4096),
    ]:
        archive(path, **case)
        try:
            convert(path, VERCMP, {"bin/vercmp": PROGRAM})
        except ValueError:
            continue
        raise AssertionError(f"Accepted unexpected package with {list(case)}")


def test_text(path):
    meta = (META.replace(b"vercmp", b"xostext").replace(b"3.5.4-1", b"1.0-1")
            .replace(b"Compare two package versions with libalpm", b"Read regular files with cat and head")
            .replace(b"size = 25", b"size = 8"))
    cat = ("bin/cat", b"CAT1")
    head = ("bin/head", b"HEAD")
    built = dict([cat, head])
    archive(path, meta, files=[head, cat])
    blob, offsets = convert(path, TEXT, built)
    assert [name for name, _, _ in offsets] == ["bin/cat", "bin/head"]
    for name, pos, size in offsets:
        assert blob[pos:pos+size] == built[name]
    for files, inputs in [
        ([cat], built), ([cat, head, head], built), ([cat, ("bin/head", b"CAT1")], built),
        ([head, ("bin/other", b"CAT1")], built), ([cat, head], dict([cat])),
        ([head, cat], {"bin/head": b"", "bin/cat": b"CAT1"}),
    ]:
        archive(path, meta, files=files)
        try:
            convert(path, TEXT, inputs)
        except ValueError:
            continue
        raise AssertionError("Accepted missing, duplicate or invalid program")
    boundary = {"bin/cat": b"c" * 49152, "bin/head": b"h" * 49152}
    archive(path, meta.replace(b"size = 8", b"size = 98304"), files=boundary.items())
    _, offsets = convert(path, TEXT, boundary)
    assert sum(n for _, _, n in offsets) == 98304
    oversized = {**boundary, "bin/head": boundary["bin/head"] + b"h"}
    archive(path, meta.replace(b"size = 8", b"size = 98305"), files=oversized.items())
    try:
        convert(path, TEXT, oversized)
    except ValueError:
        return
    raise AssertionError("Accepted more than 96 KiB across two files")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="adapter_", dir=ROOT / "build") as work:
        test(Path(work) / "makepkg.tar")
        test_text(Path(work) / "text.tar")
    print("XILIANOS MAKEPKG ADAPTER PASS")
