# SPDX-License-Identifier: GPL-3.0-only
"""Run the pinned urlencode port under Linux i386 using temporary inputs."""
import argparse
import hashlib
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

BINARY = Path(__file__).resolve().parents[1] / "build/makepkg_urlencode.elf"


class UrlencodeTool(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory(prefix="xos-urlencode-")
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.file = self.root / "pm.conf"
        self.file.write_bytes(b"[options]\n")

    def invoke(self, *args, data=b"", status=0, output=b"", error=b""):
        result = subprocess.run([BINARY, *args], cwd=self.root, input=data,
                                capture_output=True, timeout=5)
        self.assertEqual((result.returncode, result.stdout, result.stderr),
                         (status, output, error), args)

    def test_file(self):
        self.invoke("-f", "pm.conf", data=b"ignored", output=b"%5boptions%5d%0a\n")
        self.invoke("-f", "pm.conf", "-u", output=b"%5Boptions%5D%0A\n")
        self.assertEqual(self.file.read_bytes(), b"[options]\n")
        self.file.write_bytes(b"a+b%2F%00%fF!")
        self.invoke("-f", "pm.conf", "-d", output=b"a b/\x00\xff!")
        self.file.write_bytes(b"")
        self.invoke("-f", "pm.conf", output=b"\n")

    def test_filter(self):
        self.invoke(data=b"Hello world!+?%/#\n", output=b"Hello+world%21%2b%3f%25%2f%23%0a\n")
        self.invoke("-ln", data=b"a=b\nc#d\n", output=b"a%3db\nc%23d\n")
        self.invoke("-c", "a?", data=b"a?b!", output=b"%61%3fb!\n")
        self.invoke("-c:", data=b"http://", output=b"http%3a//\n")
        self.invoke("-bn", data=b"\t\xffz", output=b"\t\xffz")
        self.invoke("-d", data=b"foo+bar%2b%20%2B", output=b"foo bar+ +")

    def test_all_bytes(self):
        data = bytes(range(256)) + b"after ff"
        reserved = b"!#$%&'()*+,/:;=?@[]"
        for mode in ["-n", "-aun"]:
            expected = b"".join(
                b"+" if b == 32 else b"%%%02X" % b if "a" in mode else
                b"%%%02x" % b if b < 32 or b > 126 or b in reserved else bytes([b])
                for b in data)
            self.invoke(mode, data=data, output=expected)
            self.invoke("-d", data=expected, output=data)
            self.file.write_bytes(data)
            self.invoke("-f", "pm.conf", mode, output=expected)
            self.file.write_bytes(expected)
            self.invoke("-f", "pm.conf", "-d", output=data)

    def test_malformed(self):
        for text in (b"%", b"%0", b"%xz", b"%0 ", b"%\t11", b"%fa%\x00", b"%\n", b"%\xff"):
            result = subprocess.run([BINARY, "-d"], cwd=self.root, input=text,
                                    capture_output=True, timeout=5)
            self.assertEqual((result.returncode, result.stdout),
                             (1, b"\xfa" if text.startswith(b"%fa") else b""), text)
            self.assertRegex(result.stderr, rb"^Bad code: `[ -~]{2}'\n$", text)

    def test_options(self):
        for option in ("-z", "-c", "extra", "--invalid"):
            result = subprocess.run([BINARY, option], cwd=self.root, input=b"ignored",
                                    capture_output=True, timeout=5)
            self.assertEqual((result.returncode, result.stdout), (1, b""))
            self.assertTrue(result.stderr, option)

    def test_errors(self):
        os.mkfifo(self.root / "fifo")
        for args in [(), ("missing",), (".",), ("fifo",), ("/dev/zero",)]:
            self.invoke("-f", *args, status=1, error=b"urlencode: cannot open regular file\n")
        with open("/dev/full", "wb", buffering=0) as sink:
            result = subprocess.run([BINARY, "-f", self.file], cwd=self.root,
                                    stdin=subprocess.DEVNULL, stdout=sink,
                                    stderr=subprocess.PIPE, timeout=5)
        self.assertEqual((result.returncode, result.stderr), (1, b"urlencode: write failed\n"))
        fd = os.open(self.root, os.O_RDONLY | os.O_DIRECTORY)
        try:
            result = subprocess.run([BINARY, "-n"], cwd=self.root, stdin=fd,
                                    capture_output=True, timeout=5)
        finally:
            os.close(fd)
        self.assertEqual((result.returncode, result.stdout, result.stderr),
                         (1, b"", b"urlencode: read failed\n"))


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
    tests = unittest.defaultTestLoader.loadTestsFromTestCase(UrlencodeTool)
    result = unittest.TextTestRunner(verbosity=2 if opts.verbose else 1).run(tests)
    if not result.wasSuccessful():
        raise SystemExit(1)
