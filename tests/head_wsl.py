# SPDX-License-Identifier: GPL-3.0-only
"""Check the Linux i386 head ELF in a private WSL directory."""
import argparse
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

BINARY = Path(__file__).resolve().parents[1] / "build/makepkg_head.elf"


class HeadTool(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="xos-head-")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.file = self.root / "sample"
        self.file.write_bytes(b"alpha\nbeta\n")

    def invoke(self, *args, status=0, output=b"", error=b""):
        result = subprocess.run([BINARY, *args], cwd=self.root, stdin=subprocess.DEVNULL,
                                capture_output=True, timeout=5)
        self.assertEqual((result.returncode, result.stdout, result.stderr),
                         (status, output, error), args)

    def test_default_limit_and_final_fragment(self):
        first = b"".join(b"line%d\n" % i for i in range(10))
        self.file.write_bytes(first + b"other")
        self.invoke("sample", output=first)
        self.invoke("-n", "0001", self.file, output=b"line0\n")
        self.invoke("-n", "4294967295", self.file, output=first + b"other")
        self.invoke("-n", "0", self.file)
        self.assertEqual(self.file.read_bytes(), first + b"other")
        self.file.write_bytes(b"")
        self.invoke("sample")

    def test_binary_and_chunk_boundaries(self):
        for length in (0, 510, 511, 512, 513, 1023, 1024, 2049):
            first = b"x" * length + b"\n"
            second = b"\0\r\xff\n"
            data = first + second + b"\nlast\0byte"
            self.file.write_bytes(data)
            self.invoke("-n", "1", self.file, output=first)
            self.invoke("-n", "2", self.file, output=first + second)
            self.invoke("-n", "3", self.file, output=first + second + b"\n")
            self.invoke("sample", output=data)
            self.assertEqual(self.file.read_bytes(), data)

    def test_invalid_commands(self):
        bad = [(), ("-",), ("",), ("-n", "1"), ("-c", "1", self.file),
               ("-n", "0", "-"), ("sample", "sample")]
        bad.extend(("-n", n, self.file) for n in
                   ("", "-1", "+1", "1a", " 1", "1 ", "1\n", "4294967296", "9" * 50))
        for args in bad:
            self.invoke(*args, status=2, error=b"Usage: head [-n COUNT] FILE\n")

    def test_non_regular_and_missing(self):
        os.mkfifo(self.root / "fifo")
        for path in (".", "/dev/null", "fifo"):
            self.invoke(path, status=1, error=b"head: regular file required\n")
        self.invoke("-n", "0", "missing", status=1, error=b"head: cannot stat file\n")
        self.assertFalse((self.root / "missing").exists())

    def test_output_error(self):
        with open("/dev/full", "wb") as sink:
            p = subprocess.run([BINARY, self.file], cwd=self.root, stdin=subprocess.DEVNULL,
                               stdout=sink, stderr=subprocess.PIPE, timeout=5)
        self.assertEqual((p.returncode, p.stderr), (1, b"head: write failed\n"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("elf", type=Path, nargs="?", default=BINARY)
    parser.add_argument("-v", "--verbose", action="store_true")
    opts = parser.parse_args()
    BINARY = opts.elf.resolve(strict=True)
    tests = unittest.defaultTestLoader.loadTestsFromTestCase(HeadTool)
    result = unittest.TextTestRunner(verbosity=2 if opts.verbose else 1).run(tests)
    if not result.wasSuccessful():
        raise SystemExit(1)
    print("XILIANOS HEAD TOOL WSL PASS")
