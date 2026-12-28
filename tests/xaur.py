# SPDX-License-Identifier: GPL-3.0-only
"""Offline tests for the reviewed source caches and AUR metadata reader."""
import contextlib
from io import StringIO
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import xaur


class Aur(unittest.TestCase):
    def test_name(self):
        with patch("subprocess.run", side_effect=AssertionError("unexpected subprocess")):
            for name in ("", "-option", ".git", "../hello", "hello\\x", "hello;echo",
                         "two words", "a\n", "x" * 129):
                with self.assertRaises(ValueError):
                    xaur.inspect(name, Path("."))

    def test_readonly(self):
        data = (b"pkgbase = example\npkgver = 9\narch = i686\narch = x86_64\n"
                b"pkgdesc = $(echo untrusted) \x1b[2J\npkgname = tool\npkgname = tool-debug\n")
        with self.assertRaises(ValueError):
            xaur.metadata("hello", data)
        with self.assertRaises(ValueError):
            xaur.metadata("example", data + b"invalid row")
        output = StringIO()
        with contextlib.redirect_stdout(output):
            self.assertFalse(xaur.report("example", "123", {".SRCINFO": data}))
        self.assertNotIn("\x1b", output.getvalue())
        self.assertIn("$(echo untrusted)", output.getvalue())
        self.assertEqual(xaur.metadata("example", data)["pkgname"], ["tool", "tool-debug"])

    def test_cache_entries(self):
        with tempfile.TemporaryDirectory(dir=ROOT / "build") as temp:
            entry = Path(temp) / "commit"
            entry.write_bytes(b"0" * 65)
            with self.assertRaises(ValueError):
                xaur.cached(entry, 64)
            with self.assertRaises(ValueError):
                xaur.cached(Path(temp), 64)
            with self.assertRaises(ValueError):
                xaur.cached(Path(temp) / ".." / Path(temp).name / "commit", 65)

    def test_offline(self):
        for name, port in xaur.PORTS.items():
            with self.subTest(port=name):
                self.check_port(port)

    def check_port(self, port):
        original_cache = ROOT / "build/aur" / port.revision
        with tempfile.TemporaryDirectory(dir=ROOT / "build") as temp:
            cache = Path(temp) / "copy"
            shutil.copytree(original_cache, cache)
            with patch.object(xaur, "urlopen", side_effect=AssertionError("network")), \
                    patch.object(xaur, "inspect", side_effect=AssertionError("git")), \
                    contextlib.redirect_stdout(StringIO()):
                src = xaur.prepare(port, cache, True)
                self.assertEqual(src.read_bytes(), (original_cache / (port.recipe.name + ".c")).read_bytes())
                for name in ("commit", *port.digests):
                    with self.subTest(name=name):
                        target = cache / name
                        original = target.read_bytes()
                        target.write_bytes(original + b"bad")
                        with self.assertRaises(ValueError):
                            xaur.prepare(port, cache, True)
                        self.assertEqual(target.read_bytes(), original + b"bad")
                        target.write_bytes(original)


if __name__ == "__main__":
    unittest.main()
