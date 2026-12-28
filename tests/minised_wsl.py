# SPDX-License-Identifier: GPL-3.0-only
"""Run the pinned minised port under Linux i386 using temporary inputs."""
import argparse
import hashlib
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

BINARY = Path(__file__).resolve().parents[1] / "build/makepkg_minised.elf"


class MinisedTool(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory(prefix="xos-minised-")
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)

    def invoke(self, *args, data=b"", status=0, output=b"", error=b""):
        result = subprocess.run([BINARY, *args], cwd=self.root, input=data,
                                capture_output=True, timeout=5)
        self.assertEqual((result.returncode, result.stdout, result.stderr),
                         (status, output, error), args)

    def test_board_file(self):
        f = self.root / "msg"
        f.write_bytes(b"red-red")
        self.invoke("s/red/blue/g", "msg", output=b"blue-blue")
        self.invoke("s/red/blue/", "msg", output=b"blue-red")
        self.invoke("s/red/blue/2", "msg", output=b"red-blue")
        self.assertEqual(f.read_bytes(), b"red-red")

    def test_stdin(self):
        self.invoke("s/Chaos/XOS/", data=b"Sweetmorn, Chaos 1, 3192 YOLD\n",
                    output=b"Sweetmorn, XOS 1, 3192 YOLD\n")
        self.invoke("s/a/b/")
        self.invoke("s/a/b/", data=b"a\n\na", output=b"b\n\nb")
        self.invoke("s/$/./g", data=b"a\nb", output=b"a.\nb.")
        self.invoke("s/123//g", data=b"123 test 123\n123\n", output=b" test \n\n")
        self.invoke("s/old/new/g", data=b"old\xcf\x80old", output=b"new\xcf\x80new")

    def test_filters(self):
        data = b"first\nsecond\nthird\nlast\n"
        self.invoke("-n", "2,3p", data=data, output=b"second\nthird\n")
        self.invoke("-n", "$p", data=data, output=b"last\n")
        self.invoke("/^s/d", data=data, output=b"first\nthird\nlast\n")
        self.invoke("-n", "s/[a-z]*d$/<&>/p", data=data, output=b"<second>\n<third>\n")
        self.invoke(r"s/\([a-z]*\)=\([0-9]*\)/\2:\1/", data=b"id=107\n",
                    output=b"107:id\n")
        self.invoke("-e", "s/first/1/", "-e", "s/last/4/", data=data,
                    output=b"1\nsecond\nthird\n4\n")

    def test_multi_file(self):
        (self.root / "a").write_bytes(b"one\n")
        (self.root / "b").write_bytes(b"two\nthree\n")
        self.invoke("-e", "", "a", "b", output=b"one\ntwo\nthree\n")
        self.invoke("-n", "$p", "a", "b", output=b"three\n")
        self.invoke("s/o/O/g", "a", "b", data=b"ignored", output=b"One\ntwO\nthree\n")

    def test_limits(self):
        self.invoke("s/a/b/", data=b"x"*3999 + b"\n", output=b"x"*3999 + b"\n")
        self.invoke("s/a/b/", data=b"x"*4001, status=2, error=b"minised: line too long\n")
        self.invoke("s/a/b/", data=b"x\0y\n", status=2, error=b"minised: binary input\n")
        self.invoke("s/a/aaa/", data=b"a" + b"x"*3998, status=2, error=b"sed: line too long\n")
        self.invoke("s/" + "x"*192 + "/a/", status=2,
                    error=b"minised: expected short ASCII expressions\n")

    def test_errors(self):
        self.invoke("s/x/y/", "missing", data=b"x", status=2,
                    error=b"minised: cannot open missing\n")
        os.mkfifo(self.root / "fifo")
        for path in (".", "fifo", "/dev/zero"):
            self.invoke("s/x/y/", path, status=2, error=f"minised: cannot open {path}\n".encode())
        self.invoke("s/broken", status=2, error=b"sed: RE not terminated: s/broken\n")
        self.invoke("-e", status=2)
        self.invoke("-f", "missing", status=2, error=b"minised: file commands disabled\n")
        with open("/dev/full", "wb", buffering=0) as sink:
            result = subprocess.run([BINARY, "s/x/y/"], cwd=self.root, input=b"x",
                                    stdout=sink, stderr=subprocess.PIPE, timeout=5)
            self.assertEqual((result.returncode, result.stderr), (2, b"minised: write failed\n"))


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
    tests = unittest.defaultTestLoader.loadTestsFromTestCase(MinisedTool)
    result = unittest.TextTestRunner(verbosity=2 if opts.verbose else 1).run(tests)
    if not result.wasSuccessful():
        raise SystemExit(1)
