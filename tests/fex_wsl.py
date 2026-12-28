# SPDX-License-Identifier: GPL-3.0-only
"""Run the pinned fex port under Linux i386 using temporary inputs."""
import argparse
import hashlib
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

BINARY = Path(__file__).resolve().parents[1] / "build/makepkg_fex.elf"


class FexTool(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory(prefix="xos-fex-")
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)

    def invoke(self, *args, data=b"", status=0, output=b"", error=b""):
        result = subprocess.run([BINARY, *args], cwd=self.root, input=data,
                                capture_output=True, timeout=5)
        self.assertEqual((result.returncode, result.stdout, result.stderr),
                         (status, output, error), args)
        return result.stdout

    def test_board_file(self):
        f = self.root / "fields"
        f.write_bytes(b"red:green:blue")
        self.invoke("-f", f.name, ":2", output=b"green\n")
        self.invoke("-f", f.name, ":{1,-1}", output=b"red:blue\n")
        self.assertEqual(f.read_bytes(), b"red:green:blue")

    def test_stdin(self):
        self.invoke("-v", output=b"2.0.0\n")
        self.invoke("2", data=b"Sweetmorn, Chaos 1\n", output=b"Chaos\n")
        self.invoke("1.1", "-1", data=b"foo.bar baz\nleft.right  tail",
                    output=b"foo baz\nleft tail\n")
        self.invoke("0", data=b"  x y\n\nz", output=b"  x y\nz\n")
        self.invoke("9", data=b"x y")
        self.invoke("2")

    def test_selectors(self):
        data = b"one:two:three:four\n"
        for selector, wanted in ((":{2:3}", b"two:three"), (":{2:}", b"two:three:four"),
                                 (":{:2}", b"one:two"), (":{-1,1}", b"four:one"),
                                 ("0:{1,-1}", b"one:four")):
            self.invoke(selector, data=data, output=wanted + b"\n")
        self.invoke(":{?1,2,3}", data=b"a::b:c", output=b"a::b\n")
        self.invoke(":2", data=b"a::b:c", output=b"b\n")

    def test_limits(self):
        for n in (1, 1023, 1024, 1025, 4096):
            self.invoke("1", data=b"x" * n, output=b"x" * n + b"\n")
        self.invoke(":{1,2}", data=b"a" * 1024 + b":b", output=b"a" * 1024 + b":b\n")
        self.invoke("1", data=b"x" * 4097, status=1, error=b"fex: line too long\n")
        self.invoke("0", data=b"z\0x", status=1, error=b"fex: embedded NUL\n")
        self.invoke("{0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0}", data=b"x" * 4096,
                    status=1, error=b"fex: result too long\n")

    def test_errors(self):
        self.invoke(":/foo/", data=b"foo", status=1, error=b"fex: regex selectors unavailable\n")
        self.invoke("{1,x}", data=b"x", status=1, error=b"fex: bad index\n")
        self.invoke("{3:1}", data=b"x", status=1, error=b"start > end is invalid: 3 > 1\n")
        self.invoke("-f", ".", "1", status=1, error=b"fex: cannot open input\n")
        self.invoke("-f", "missing", "1", status=1, error=b"fex: cannot open input\n")
        self.invoke("-f", status=1, error=b"fex: expected -f file selector\n")

    def test_io_errors(self):
        fd = os.open(self.root, os.O_RDONLY)
        try:
            result = subprocess.run([BINARY, "1"], cwd=self.root, stdin=fd,
                                    capture_output=True, timeout=5)
        finally:
            os.close(fd)
        self.assertEqual((result.returncode, result.stdout, result.stderr),
                         (1, b"", b"fex: read failed\n"))
        with open("/dev/full", "wb", buffering=0) as sink:
            result = subprocess.run([BINARY, "1"], cwd=self.root, input=b"x", stdout=sink,
                                    stderr=subprocess.PIPE, timeout=5)
        self.assertEqual((result.returncode, result.stderr), (1, b"fex: write failed\n"))

    def test_license(self):
        elf = BINARY.read_bytes()
        self.assertIn(b"Copyright 2007-2011 Jordan Sissel", elf)
        self.assertIn(b"Modified for XilianOS", elf)
        license_bytes = elf[elf.index(b"\n                                 Apache License"):].split(b"\0", 1)[0]
        self.assertEqual(hashlib.sha256(license_bytes).hexdigest(),
                         "cfc7749b96f63bd31c3c42b5c471bf756814053e847c10f3eb003417bc523d30")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("elf", type=Path, nargs="?", default=BINARY)
    parser.add_argument("-v", "--verbose", action="store_true")
    opts = parser.parse_args()
    BINARY = opts.elf.resolve(strict=True)
    elf = BINARY.read_bytes()
    if elf[:6] != b"\x7fELF\x01\x01" or elf[16:20] != b"\x02\x00\x03\x00":
        raise SystemExit("Expected little-endian i386 ET_EXEC")
    print(BINARY.name, "SHA256", hashlib.sha256(elf).hexdigest(), flush=True)
    tests = unittest.defaultTestLoader.loadTestsFromTestCase(FexTool)
    result = unittest.TextTestRunner(verbosity=2 if opts.verbose else 1).run(tests)
    if not result.wasSuccessful():
        raise SystemExit(1)
