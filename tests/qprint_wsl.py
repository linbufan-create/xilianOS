# SPDX-License-Identifier: GPL-3.0-only
"""Run the pinned qprint port under Linux i386 using temporary inputs."""
import argparse
import binascii
import hashlib
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

BINARY = Path(__file__).resolve().parents[1] / "build/makepkg_qprint.elf"


class QprintTool(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory(prefix="xos-qprint-")
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)

    def invoke(self, *args, data=b"", status=0, output=b"", error=b""):
        result = subprocess.run([BINARY, *args], cwd=self.root, input=data,
                                capture_output=True, timeout=5)
        self.assertEqual((result.returncode, result.stdout, result.stderr),
                         (status, output, error), args)
        return result.stdout

    def test_board_file(self):
        f = self.root / "qp"
        f.write_bytes(b"X=69lian=21")
        self.invoke("-d", f.name, output=b"Xilian!")
        self.invoke("-e", f.name, output=b"X=3D69lian=3D21=\r\n")
        self.invoke("--decode", "-", "-", data=f.read_bytes(), output=b"Xilian!")
        self.assertEqual(f.read_bytes(), b"X=69lian=21")

    def test_binary(self):
        # Independent MIME reference in both directions, including all byte
        # values, embedded NUL, and lines containing only trailing whitespace.
        data = bytes(range(256)) * 2 + b"\x00\t \r\n"
        encoded = subprocess.run([BINARY, "--encode", "--binary"], cwd=self.root,
                                 input=data, capture_output=True, timeout=5, check=True)
        self.assertFalse(encoded.stderr)
        self.assertTrue(encoded.stdout.endswith(b"=\r\n"))
        self.assertEqual(binascii.a2b_qp(encoded.stdout), data)
        self.invoke("-d", data=encoded.stdout, output=data)
        self.invoke("-d", data=binascii.b2a_qp(data, quotetabs=True, istext=False),
                    output=data)

    def test_paranoid(self):
        data = bytes(range(256))
        expected = b"".join(b"".join(b"=%02X" % n for n in data[i:i+23]) + b"=\r\n"
                            for i in range(0, len(data), 23))
        self.invoke("-ebp", data=data, output=expected)
        self.invoke("--encode", "--binary", "--paranoid", data=data, output=expected)
        self.invoke("-d", data=expected, output=data)
        self.invoke("--encode", "--ebcdic", data=b"X@{}", output=b"X=40=7B=7D=\r\n")

    def test_line_endings(self):
        self.invoke("-e")
        self.invoke("-d")
        self.invoke("-e", data=b"a \nB\t\r\nc\r", output=b"a=20\r\nB=09\r\nc\r\n")
        self.invoke("-d", data=b"=61=\r\n=62=\n=63\n", output=b"abc\n")
        self.invoke("-d", data=b"x\r\ny\n\rz\r\r", output=b"x\ny\nz\n\n")
        self.invoke("-d", data=b"x=3dy=3D", output=b"x=y=")
        self.invoke("-e", data=b"a\n\nB\r\rC\n\rD", output=b"a\r\n\r\nB\r\n\r\nC\r\nD=\r\n")
        self.invoke("-eb", data=b"A\nB\r\nC", output=b"A=0AB=0D=0AC=\r\n")
        self.invoke("-e", data=b"\xe6\x98\x9f", output=b"=E6=98=9F=\r\n")

    def test_wrapping(self):
        for n in (1, 69, 70, 71, 140, 141):
            expected = b"".join(b"x" * min(70, n - i) + b"=\r\n" for i in range(0, n, 70))
            self.invoke("-e", data=b"x" * n, output=expected)
            self.invoke("-d", data=expected, output=b"x" * n)
        self.invoke("-e", data=b"x" * 68 + b"=", output=b"x" * 68 + b"=\r\n=3D=\r\n")

    def test_decode_errors(self):
        self.invoke("-d", data=b"x=\r\ny\n\r=QQ", status=1, output=b"xy\n",
                    error=b'Error: bad equal sign escape "=QQ" at byte 7 (0x7) of input.\n')
        self.invoke("-d", data=b"=G0Z", status=1, output=b"Z",
                    error=b'Error: bad equal sign escape "=G0" at byte 0 (0x0) of input.\n')
        self.invoke("-dn", data=b"x=G0", status=1, output=b"x")
        self.invoke("--decode", "--noerrcheck", data=b"=a", status=1)
        self.invoke("-d", data=b"x=", status=1, output=b"x",
                    error=b"Error: unexpected end of file after soft line break sequence "
                          b"at byte 1 (0x1) of input.\n")

    def test_options(self):
        self.invoke(status=2, error=b"Please specify --encode (-e) or --decode (-d).\n")
        self.invoke("-ed", status=2, error=b"Cannot simultaneously encode and decode.\n")
        self.invoke("--encode-junk", status=2, error=b"invalid option or missing argument: --encode-junk\n")
        for opt, expected in [("--version", b"qprint 1.1\n"), ("--help", b"qprint 1.1 -"),
                              ("-u", b"qprint 1.1 -"), ("--copyright", b"Original qprint")]:
            result = subprocess.run([BINARY, opt], cwd=self.root, input=b"", capture_output=True,
                                    timeout=5, check=True)
            self.assertTrue(result.stdout.startswith(expected), opt)
            self.assertFalse(result.stderr)

    def test_read_only(self):
        f = self.root / "in"
        f.write_bytes(b"=41")
        self.invoke("-d", "in", "in", status=2, error=b"Cannot open output file in\n")
        self.invoke("-d", "in", "out", status=2, error=b"Cannot open output file out\n")
        self.assertEqual(f.read_bytes(), b"=41")
        self.assertFalse((self.root / "out").exists())
        os.mkfifo(self.root / "fifo")
        for name in ("absent", ".", "fifo", "/dev/zero"):
            self.invoke("-e", name, status=2, error=f"Cannot open input file {name}\n".encode())

    def test_stream_failures(self):
        fd = os.open(self.root, os.O_RDONLY | os.O_DIRECTORY)
        try:
            result = subprocess.run([BINARY, "-e"], cwd=self.root, stdin=fd,
                                    capture_output=True, timeout=5)
        finally:
            os.close(fd)
        self.assertEqual((result.returncode, result.stdout, result.stderr),
                         (2, b"", b"qprint: read failed\n"))
        with open("/dev/full", "wb", buffering=0) as sink:
            result = subprocess.run([BINARY, "-d"], cwd=self.root, input=b"=41", stdout=sink,
                                    stderr=subprocess.PIPE, timeout=5)
        self.assertEqual((result.returncode, result.stderr), (2, b"qprint: write failed\n"))

    def test_license(self):
        elf = BINARY.read_bytes()
        notice = elf[elf.index(b"\nThis software is in the public domain."):].split(b"\0", 1)[0]
        self.assertEqual(hashlib.sha256(notice).hexdigest(),
                         "3bd4089942977a357fed0d3c84b6ea877000c20c7c344c2feabf4b10db9f7495")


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
    tests = unittest.defaultTestLoader.loadTestsFromTestCase(QprintTool)
    result = unittest.TextTestRunner(verbosity=2 if opts.verbose else 1).run(tests)
    if not result.wasSuccessful():
        raise SystemExit(1)
