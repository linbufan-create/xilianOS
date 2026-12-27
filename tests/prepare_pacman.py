# SPDX-License-Identifier: GPL-3.0-only
"""Offline preparation checks. Run scripts/prepare_pacman.py once to seed build/."""
from io import BytesIO
from pathlib import Path
import sys
import tarfile
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import prepare_pacman as port


class Preparation(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory(dir=port.BUILD)
        self.addCleanup(temp.cleanup)
        self.archive = port.BUILD / port.ARCHIVE
        self.build = Path(temp.name)
        for mock in (patch.object(port, "BUILD", self.build),
                     patch.object(port, "urlopen", side_effect=AssertionError("network"))):
            mock.start()
            self.addCleanup(mock.stop)

    def test_real_source_and_local_changes(self):
        source = port.prepare(self.archive)
        self.assertEqual(port.prepare(), source)
        self.assertEqual(sum(p.is_file() for p in source.rglob("*")), 531)
        frontend = source / "src/pacman/pacman.c"
        self.assertIn(b"pacman_query(pm_targets)", frontend.read_bytes())
        self.assertIn(b"local_db_populate", (source / "lib/libalpm/be_local.c").read_bytes())
        frontend.write_bytes(b"local change")
        with self.assertRaisesRegex(ValueError, "modified source"):
            port.prepare()
        self.assertEqual(frontend.read_bytes(), b"local change")

    def test_extra_or_missing_files(self):
        a, b = self.build / "a", self.build / "b"
        a.mkdir()
        b.mkdir()
        (a / "extra").write_bytes(b"keep me")
        for current, expected in ((a, b), (b, a)):
            with self.assertRaisesRegex(ValueError, "modified source"):
                port.verify_tree(current, expected)
        self.assertEqual((a / "extra").read_bytes(), b"keep me")

    def test_bad_digest_before_extraction(self):
        bad = self.build / "modified.tar.gz"
        data = bytearray(self.archive.read_bytes())
        data[-1] ^= 1
        bad.write_bytes(data)
        with self.assertRaisesRegex(ValueError, "SHA-256 mismatch"):
            port.prepare(bad)
        self.assertEqual(list(self.build.iterdir()), [bad])

    def test_invalid_members_and_incomplete_source(self):
        for path in ("../escape", "/root", "C:/other", "bad:stream", "dir\\file", "NUL"):
            with self.subTest(path=path), self.assertRaises(ValueError):
                port.member_path(tarfile.TarInfo(port.RELEASE + "/" + path))
        for kind in (tarfile.SYMTYPE, tarfile.LNKTYPE, tarfile.FIFOTYPE):
            member = tarfile.TarInfo(port.RELEASE + "/file")
            member.type = kind
            with self.subTest(kind=kind), self.assertRaises(ValueError):
                port.member_path(member)
        incomplete = BytesIO()
        with tarfile.open(fileobj=incomplete, mode="w:gz") as tar:
            tar.addfile(tarfile.TarInfo(port.RELEASE + "/unrelated"))
        with self.assertRaisesRegex(ValueError, "missing upstream source"):
            port.stage(incomplete.getvalue(), self.build)
        self.assertEqual(list(self.build.iterdir()), [])


if __name__ == "__main__":
    unittest.main()
