# SPDX-License-Identifier: GPL-3.0-only
"""Check source pinning offline after a pacman build has seeded the cache."""
from io import BytesIO
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import prepare_tinf as port


class TinfPreparation(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory(dir=port.BUILD)
        self.addCleanup(temp.cleanup)
        self.build = Path(temp.name).resolve()
        self.cache = self.build / port.CACHE
        self.source = (port.BUILD / port.CACHE).read_bytes()
        network = patch.object(port, "urlopen", side_effect=AssertionError("network"))
        self.fetch = network.start()
        self.addCleanup(network.stop)

    def test_pinned_download_and_clean_rebuild(self):
        self.fetch.side_effect = None
        self.fetch.return_value = BytesIO(self.source)
        out = port.prepare(self.build)
        self.assertEqual(self.cache.read_bytes(), self.source)
        self.assertEqual({f.name for f in out.iterdir()}, {Path(f).name for f in port.FILES})
        self.assertIn(b"Joergen Ibsen", (out / "LICENSE").read_bytes())
        code = (out / "tinflate.c").read_bytes()
        self.assertIn(b"d.source != d.source_end", code)
        self.assertNotIn(b"assert(", code)
        (out / "tinflate.c").write_bytes(b"local edit")
        clean = port.prepare(self.build)
        self.assertNotEqual(clean, out)
        self.assertEqual((clean / "tinflate.c").read_bytes(), code)
        self.assertEqual((out / "tinflate.c").read_bytes(), b"local edit")
        self.fetch.assert_called_once_with(port.URL, timeout=30)

    def test_bad_download_is_never_cached(self):
        self.fetch.side_effect = None
        self.fetch.return_value = BytesIO(self.source[:-1])
        with self.assertRaisesRegex(ValueError, "SHA-256 mismatch"):
            port.prepare(self.build)
        self.assertEqual(list(self.build.iterdir()), [])

    def test_invalid_cache_stops_before_extraction(self):
        for data in (self.source + b"x", self.source[:-1],
                     bytes([self.source[0] ^ 1]) + self.source[1:]):
            with self.subTest(size=len(data)):
                self.cache.write_bytes(data)
                with self.assertRaisesRegex(ValueError, "SHA-256 mismatch"):
                    port.prepare(self.build)
                self.assertEqual(list(self.build.iterdir()), [self.cache])
                self.assertEqual(self.cache.read_bytes(), data)

    def test_explicit_archive_is_offline(self):
        archive = self.build / "upstream.tar.gz"
        archive.write_bytes(self.source)
        out = port.prepare(self.build, archive)
        self.assertTrue((out / "tinfgzip.c").is_file())
        self.assertFalse(self.cache.exists())
        self.assertEqual(archive.read_bytes(), self.source)


if __name__ == "__main__":
    unittest.main()
