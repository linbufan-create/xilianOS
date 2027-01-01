# SPDX-License-Identifier: GPL-3.0-only
"""Offline policy tests and a multi-file, recipe-free i386 build."""
import argparse
import bz2
from gzip import decompress
from hashlib import sha256, sha512
from io import BytesIO
import json
import lzma
from pathlib import Path
from random import Random
import subprocess
import sys
import tarfile
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import aur_auto as auto
import xaur


def bundle(items, *, suffix=".tar.gz"):
    buf = BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz" if suffix == ".tar.gz" else "w") as tar:
        for path, data in items:
            member = tarfile.TarInfo(path)
            if data is None:
                member.type = tarfile.SYMTYPE
                member.linkname = "elsewhere"
                data = b""
            member.size = len(data)
            tar.addfile(member, BytesIO(data))
    if suffix == ".tar.xz":
        return lzma.compress(buf.getvalue(), preset=0)
    if suffix == ".tar.bz2":
        return bz2.compress(buf.getvalue())
    return buf.getvalue()


def metadata(data):
    return (f"pkgbase = bitsample\npkgver = 1\npkgrel = 2\narch = x86_64\n"
            f"pkgdesc = Bit scan sample\nlicense = MIT\n"
            f"source = bits.tar.gz::https://github.com/example/bits/archive/refs/tags/v1.tar.gz\n"
            f"sha256sums = {sha256(data).hexdigest()}\nsha512sums = {sha512(data).hexdigest()}\n"
            "pkgname = bitsample\n").encode()


class Policy(unittest.TestCase):
    def test_recipe_only_fields(self):
        base = xaur.metadata("bitsample", metadata(b""))
        for key, values in (("pkgname", ["bitsample", "split"]), ("depends", ["glibc", "qt6"]),
                            ("source_i686", ["a.c"]), ("install", ["post"]), ("epoch", ["1"]),
                            ("pkgrel", ["2.1"]), ("makedepends", ["go"]), ("sha256sums", ["SKIP"]),
                            ("pkgdesc", ["a" * 128]), ("sha512sums", ["0" * 128] * 2)):
            with self.subTest(key=key), self.assertRaises(ValueError):
                auto.plan("bitsample", {**base, key: values})

    def test_names(self):
        for name in ("pacman", "-a", "../main", "ab\\c", "nul", "com1.log", "x" * 24, "test."):
            with self.subTest(name=name), self.assertRaises(ValueError):
                auto.validate_name(name)

    def test_paths(self):
        for member in ("/tmp/a.c", "x/../a.c", "x/C:a.c", "x/a\\b.c", "x/NUL.h", "x/link"):
            with self.subTest(member=member), self.assertRaises(ValueError):
                list(auto.archive(bundle([(member, None if member.endswith("link") else b"")])))

    def test_duplicates(self):
        data = bundle([("a/main.c", b"one"), ("a/Main.c", b"two")])
        with self.assertRaisesRegex(ValueError, "duplicate"):
            auto.collect(["a.tar.gz"], {"sha256": [sha256(data).hexdigest()]}, lambda _: data, False)

    def test_integrity_before_extract(self):
        with patch.object(auto, "archive", side_effect=AssertionError("archive")):
            with self.assertRaisesRegex(ValueError, "sha512 mismatch"):
                auto.collect(["b.tar.gz"], {"sha256": [sha256(b"").hexdigest()], "sha512": ["0" * 128]},
                             lambda _: b"", False)

    def test_direct_sources(self):
        parts = {"test.c": b"main", "test.h": b"header"}
        sums = [sha256(v).hexdigest() for v in parts.values()]
        self.assertEqual(auto.collect(list(parts), {"sha256": sums}, parts.get, False), (parts, parts))

    def test_offline_archives(self):
        for suffix, codec in ((".tar.xz", ".tar.xz"), (".tar.bz2", ".tar.bz2"),
                              (".tgz", ".tar.gz"), (".txz", ".tar.xz"), (".tbz2", ".tar.bz2")):
            with self.subTest(suffix=suffix):
                self.check_offline_archive(suffix, codec)

    def check_offline_archive(self, suffix, codec):
        data = bundle([("bits/src/main.c", b"code"), ("bits/README", b"ignored")], suffix=codec)
        filename = "bits" + suffix
        inputs = {filename: data}
        sums = {"sha256": [sha256(data).hexdigest()]}
        alias = filename + "::https://example.org/release" + codec
        with patch.object(auto, "urlopen", side_effect=AssertionError("unexpected download")):
            for source in (filename, alias):
                self.assertEqual(auto.collect([source], sums, inputs.__getitem__, False),
                                 (inputs, {"src/main.c": b"code"}))
            wrong = bundle([("bits/main.c", b"code")],
                           suffix=".tar.xz" if codec == ".tar.gz" else ".tar.gz")
            with self.assertRaises(ValueError):
                auto.collect([filename], {"sha256": [sha256(wrong).hexdigest()]}, lambda _: wrong, False)
            for name in (filename, "LICENSE" + suffix):
                with self.subTest(name=name), self.assertRaisesRegex(ValueError, "offline snapshot"):
                    auto.collect(["https://github.com/a/b/archive/v1.tar.gz",
                                  name + "::https://github.com/a/b/archive/v2.tar.gz"],
                                 {}, self.fail, True)
        with patch.object(auto, "archive", side_effect=AssertionError("unverified input")):
            with self.assertRaisesRegex(ValueError, "sha256 mismatch"):
                auto.collect([alias], {"sha256": ["0" * 64]}, inputs.__getitem__, False)

    def test_offline_stream_limits(self):
        items = [("bits/main.c", b"code")]
        for suffix, module in ((".tar.xz", lzma), (".tar.bz2", bz2)):
            data = bundle(items, suffix=suffix)
            with self.subTest(suffix=suffix), patch.dict(sys.modules, {module.__name__: None}):
                self.assertEqual(list(auto.archive(bundle(items))), [("main.c", b"code")])
                with self.assertRaisesRegex(ValueError, f"Python {module.__name__} support"):
                    list(auto.archive(data, suffix=suffix))
            for bad in (data[:-1], data + b"x", data + data, bundle(items)):
                with self.subTest(suffix=suffix, size=len(bad)), self.assertRaises(ValueError):
                    list(auto.archive(bad, suffix=suffix))
            large = module.compress(bytes(4 * auto.LIMIT + 1))
            with self.subTest(suffix=suffix), self.assertRaisesRegex(ValueError, "exceeds 8 MiB"):
                list(auto.archive(large, suffix=suffix))
        with patch.object(auto, "XZ_MEMORY", 1024), self.assertRaisesRegex(ValueError, "invalid .tar.xz"):
            list(auto.archive(bundle(items, suffix=".tar.xz"), suffix=".tar.xz"))

    def test_offline_members(self):
        for items in ([("bits/link", None)], [("bits/../a.c", b"")],
                      [("bits/a.c", b""), ("other/b.c", b"")],
                      [("bits/a.c", b""), ("bits/A.c", b"")]):
            for suffix in (".tar.xz", ".tar.bz2"):
                data = bundle(items, suffix=suffix)
                with self.subTest(items=items, suffix=suffix), self.assertRaises(ValueError):
                    auto.collect(["bits" + suffix], {"sha256": [sha256(data).hexdigest()]},
                                 lambda _: data, False)

    def test_source_tar_padding_limit(self):
        with patch.object(sys, "path", [str(ROOT), *sys.path]):
            from ports.aur.client.aur_source import source_archive

        # Preserve full records when possible. Count each header, rounded
        # payload and both end blocks when the last record would overflow.
        for files, blocks in (({"a.c": bytes(496 * 512)}, 500),
                              ({"a.c": bytes(498 * 512)}, 501),
                              ({"a.c": b"x" + bytes(509 * 512 - 1)}, 512),
                              ({"a.c": b"x", "b.c": bytes(507 * 512)}, 512)):
            with self.subTest(blocks=blocks, members=len(files)):
                raw = decompress(source_archive(files))
                self.assertEqual(len(raw), blocks * 512)
                self.assertEqual(raw[-1024:], bytes(1024))
                with tarfile.open(fileobj=BytesIO(raw), mode="r:") as tar:
                    self.assertEqual({m.name: tar.extractfile(m).read() for m in tar}, files)
        for files in ({"a.c": bytes(509 * 512 + 1)}, {"a.c": b"x", "b.c": bytes(507 * 512 + 1)}):
            with self.assertRaisesRegex(ValueError, "source tar exceeds 256 KiB"):
                source_archive(files)
        with self.assertRaisesRegex(ValueError, "compressed sources exceed 96 KiB"):
            source_archive({"a.c": Random(42).randbytes(100 * 1024)})

    def test_bzip2_mirror(self):
        with patch.object(sys, "path", [str(ROOT), *sys.path]):
            from ports.aur.network import mirror
        code = b"int main(void){return 0;}\n"
        data = bundle([("bits/src/main.c", code), ("bits/README", b"ignored")], suffix=".tar.bz2")
        info = metadata(data).replace(b".tar.gz", b".tar.bz2")
        with tempfile.TemporaryDirectory(dir=auto.cc.BUILD) as tmp, \
                patch.object(auto, "urlopen", side_effect=AssertionError("unexpected download")):
            root = Path(tmp)
            (root / ".SRCINFO").write_bytes(info)
            (root / "bits.tar.bz2").write_bytes(data)
            manifest, body = mirror.fetch("bitsample", root, library=False)
        self.assertEqual(manifest["upstream"], {"bits.tar.bz2": sha256(data).hexdigest()})
        self.assertEqual(manifest["units"], ["src/main.c"])
        self.assertEqual(body[:manifest["metadata_bytes"]], info)
        with tarfile.open(fileobj=BytesIO(body[len(info):]), mode="r:gz") as packed:
            self.assertEqual(set(packed.getnames()), {"src/main.c", ".xaur-plan"})
            self.assertEqual(packed.extractfile("src/main.c").read(), code)
            self.assertEqual(packed.extractfile(".xaur-plan").read(), b"XAU1\nI src\nC src/main.c\n")

    def test_sync_include_directories(self):
        with patch.object(sys, "path", [str(ROOT), *sys.path]):
            from ports.aur.network import mirror

        def snapshot(root, name, flags):
            directory = root / name
            directory.mkdir(exist_ok=True)
            rule = f"CPPFLAGS = {flags}\n{name}: src/main.o\n"
            data = bundle([("bits/Makefile", rule.encode("ascii")), ("bits/src/main.c", b"code"),
                           ("bits/vendor/api/x.h", b""), ("bits/include/y.h", b""),
                           ("bits/empty/README", b"ignored")])
            (directory / "bits.tar.gz").write_bytes(data)
            (directory / ".SRCINFO").write_bytes(metadata(data).replace(b"bitsample", name.encode()))

        with tempfile.TemporaryDirectory(dir=auto.cc.BUILD) as tmp, \
                patch.object(auto, "urlopen", side_effect=AssertionError("unexpected download")):
            root = Path(tmp)
            pins = root / "pins"
            pins.mkdir()
            snapshot(root, "good", "-I. -Ivendor/api -Ivendor -I./vendor/api -Iinclude")
            for path in ("missing", "Vendor/api", "ven", "src/main.c", "empty"):
                snapshot(root, "bad", "-I" + path)
                with self.subTest(path=path), self.assertRaisesRegex(ValueError, "bad: missing include"):
                    mirror.prepare_tree(pins, ["good", "bad"], "192.168.1.8", 8080, root)
                self.assertEqual(list(pins.iterdir()), [])
            manifest, body = mirror.fetch("good", root / "good", library=False)
            self.assertEqual(manifest["include_count"], 5)
            with tarfile.open(fileobj=BytesIO(body[manifest["metadata_bytes"]:]), mode="r:gz") as packed:
                self.assertEqual(packed.extractfile(".xaur-plan").read().splitlines(),
                                 [b"XAU1", b"I vendor/api", b"I vendor", b"I include", b"I src",
                                  b"C src/main.c"])

    def test_online(self):
        data = bundle([("a/main.c", b"ok")])
        fields = xaur.metadata("bitsample", metadata(data))
        _, _, entries, hashes = auto.plan("bitsample", fields)
        with patch.object(auto, "urlopen", return_value=BytesIO(data)) as fetch:
            _, files = auto.collect(entries, hashes, self.fail, True)
            fetch.assert_called_once_with("https://codeload.github.com/example/bits/tar.gz/refs/tags/v1",
                                          timeout=45)
            self.assertEqual(files, {"main.c": b"ok"})

    def test_no_fetch_before_policy(self):
        with patch.object(auto, "urlopen", side_effect=AssertionError("unexpected download")):
            with self.assertRaisesRegex(ValueError, "unsupported source"):
                auto.collect(["https://github.com/a/b/archive/v1.tar.gz", "Makefile.patch"],
                             {}, self.fail, True)

    def test_no_arbitrary_download(self):
        for entry in ("https://example.com/a.c", "git+https://github.com/a/b.git",
                      "a::../../main.c", "https://github.com/../b/archive/v1.tar.gz"):
            with self.subTest(entry=entry), self.assertRaises(ValueError):
                auto.collect([entry], {}, self.fail, True)


def integration():
    data = bundle([
        ("bits-1/include/bits.h", b"int low(unsigned); int high(unsigned);\n"),
        ("bits-1/src/count.c", b'#include "bits.h"\nint low(unsigned n){return __builtin_ctz(n);}\n'
                               b'int high(unsigned n){return __builtin_clz(n);}\n'),
        ("bits-1/src/main.c", b'#include <stdio.h>\n#include <stdlib.h>\n#include "bits.h"\n'
                              b'#include <ctype.h>\n#include <string.h>\n'
                              b'int main(void){char *s=strdup("aB");'
                              b'if(!s||toupper(s[0])!=65||tolower(s[1])!=98||!isxdigit(s[0])'
                              b'||isprint(EOF)||!strstr(s,"B"))return EXIT_FAILURE;free(s);printf("%d %d\\n",low(8),high(8));return EXIT_SUCCESS;}\n'),
    ])
    with tempfile.TemporaryDirectory(dir=auto.cc.BUILD, prefix="obj_fixture_") as tmp:
        root = Path(tmp)
        (root / ".SRCINFO").write_bytes(metadata(data))
        (root / "bits.tar.gz").write_bytes(data)
        (root / "PKGBUILD").write_bytes(b"exit 42\n")
        cmd = [sys.executable, "-B", ROOT / "scripts/xaur.py", "--auto", "bitsample", "--snapshot", root]
        result = subprocess.check_output(cmd, text=True)
        print(result, flush=True)
        directory = Path(result.split("Automatic package: ")[-1].strip())
        info = json.loads((directory / "manifest.json").read_bytes())
        if not {"bsf", "bsr"} <= set(info["lowered"]):
            raise AssertionError(info)
        (root / "bits.tar.gz").write_bytes(data + b"x")
        bad = subprocess.run(cmd, capture_output=True, text=True)
        if not bad.returncode or "sha256 mismatch" not in bad.stderr:
            raise AssertionError(bad)
        subprocess.run([sys.executable, "-B", ROOT / "tests/aur_auto_i386.py", directory], check=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--guest", action="store_true")
    args = parser.parse_args()
    if not unittest.main(argv=[sys.argv[0]], exit=False).result.wasSuccessful():
        sys.exit(1)
    if args.guest:
        auto.cc.BUILD.mkdir(exist_ok=True)
        integration()
