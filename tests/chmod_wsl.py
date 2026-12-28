# SPDX-License-Identifier: GPL-3.0-only
"""Run the freestanding Linux i386 chmod client in private WSL directories."""
import argparse
from pathlib import Path
import stat
import subprocess
import tempfile
import unittest

BINARY = Path(__file__).resolve().parents[1] / "build/chmod_tool.elf"


class ChmodTool(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="xos-chmod-tool-")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.file = self.root / "sample"
        self.file.write_bytes(b"keep content\n")

    def invoke(self, *args, status=0, error=b""):
        p = subprocess.run([BINARY, *args], cwd=self.root, umask=0o077,
                           stdin=subprocess.DEVNULL, capture_output=True, timeout=5)
        self.assertEqual((p.returncode, p.stdout, p.stderr), (status, b"", error), args)

    def test_numeric_modes(self):
        before = self.file.stat().st_ino
        for mode in range(0o1000):
            for text in (f"{mode:03o}", f"{mode:04o}"):
                self.invoke(text, self.file.name)
                self.assertEqual(stat.S_IMODE(self.file.stat().st_mode), mode, text)
        self.invoke("0640", self.file)
        self.assertEqual(self.file.stat().st_ino, before)
        self.assertEqual(stat.S_IMODE(self.file.stat().st_mode), 0o640)
        self.assertEqual(self.file.read_bytes(), b"keep content\n")

    def test_invalid_commands_preserve_mode(self):
        option = self.root / "-R"
        option.write_bytes(b"not an option")
        self.invoke("0600", "./-R")
        self.invoke("0644", self.file.name)
        modes = ("", "0", "77", "00000", "07550", "2755", "4755", "1777", "+x",
                 "u+rwx", "-R", "888", "0o777", "755x", " 755", "755 ", "755\n")
        calls = [(), ("755",), ("755", ""), ("755", "-R"),
                 ("755", self.file.name, "./-R"), ("-R", "755", self.file.name)]
        calls.extend((mode, self.file.name) for mode in modes)
        for args in calls:
            self.invoke(*args, status=2, error=b"Usage: chmod MODE FILE\n")
            self.assertEqual(stat.S_IMODE(self.file.stat().st_mode), 0o644, args)
            self.assertEqual(stat.S_IMODE(option.stat().st_mode), 0o600, args)

    def test_directory_and_errors(self):
        folder = self.root / "new folder"
        folder.mkdir()
        self.invoke("0710", folder.name)
        self.assertEqual(stat.S_IMODE(folder.stat().st_mode), 0o710)
        for name in ("missing", "sample/", "missing/../sample"):
            self.invoke("755", name, status=1, error=b"chmod: cannot change mode\n")
        self.assertFalse((self.root / "missing").exists())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("elf", type=Path, nargs="?", default=BINARY)
    parser.add_argument("-v", "--verbose", action="store_true")
    opts = parser.parse_args()
    BINARY = opts.elf.resolve(strict=True)
    tests = unittest.defaultTestLoader.loadTestsFromTestCase(ChmodTool)
    result = unittest.TextTestRunner(verbosity=2 if opts.verbose else 1).run(tests)
    if not result.wasSuccessful():
        raise SystemExit(1)
    print("XILIANOS CHMOD TOOL WSL PASS")
