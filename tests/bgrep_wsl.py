# SPDX-License-Identifier: GPL-3.0-only
"""Run the pinned bgrep port under Linux i386 using temporary inputs."""
import argparse
import hashlib
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

BINARY = Path(__file__).resolve().parents[1] / "build/makepkg_bgrep.elf"


class BgrepTool(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory(prefix="xos-bgrep-")
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)

    def invoke(self, *args, data=b"", status=0, output=b"", error=b""):
        result = subprocess.run([BINARY, *args], cwd=self.root, input=data,
                                capture_output=True, timeout=5)
        self.assertEqual((result.returncode, result.stdout, result.stderr),
                         (status, output, error), args)
        return result.stdout

    def test_board_file(self):
        f = self.root / "bytes"
        f.write_bytes(b"XOS-XOS")
        self.invoke("-c", "584f53", f.name, output=b"2\n")
        self.invoke("-b", "58??53", f.name, output=b"00000000\n00000004\n")
        self.invoke("-c", "00", f.name, status=1, output=b"0\n")
        self.assertEqual(f.read_bytes(), b"XOS-XOS")

    def test_stdin(self):
        self.invoke("--version", output=b"bgrep 1.0\n")
        self.invoke("-b", "4368616f73", data=b"Sweetmorn, Chaos 1, 3192 YOLD\n",
                    output=b"0000000b\n")
        self.invoke("--byte-offset", "00ff", "-", data=b"\x00\xff\x1a\x00\xff",
                    output=b"00000000\n00000003\n")
        self.invoke("-c", "4141", data=b"A", status=1, output=b"0\n")
        self.invoke("-c", "??", status=1, output=b"0\n")
        self.invoke("--quiet", "00", data=b"\0")
        self.invoke("--quiet", "ff", data=b"\0", status=1)
        self.invoke("-Fb", "4141", data=b"AAAA", output=b"00000000\n")
        self.invoke("-c", "4141", data=b"AAAA", output=b"3\n")

    def test_patterns(self):
        self.invoke("-b", "(61??)*5 62*3 " + '"ok"*2', data=b"-a1a2a3a4a5bbbokok",
                    output=b"00000001\n")
        self.invoke("-c", r'"a\"b"', data=b'a"b', output=b"1\n")
        self.invoke("-c", "--hex-pattern=41*2x3", data=b"A" * 7, output=b"2\n")
        self.invoke("-c", "-x", "41*1k", data=b"A" * 1024, output=b"1\n")
        self.invoke("-c", "41*1kB", data=b"A" * 1024, output=b"25\n")

    def test_boundary_and_skip(self):
        raw = bytes(range(256)) * 18
        offsets = [i for i in range(2050, len(raw)) if raw[i:i+3] == b"\xfe\xff\x00"]
        self.invoke("-b", "-s", "2050", "feff00", data=raw,
                    output=b"".join(b"%08x\n" % i for i in offsets))
        for n in (0, 1, 2046, 2047, 2048, 2049, 4095, 4096, 8191):
            self.invoke("-b", "58??53", data=b"a"*n + b"XOS", output=b"%08x\n" % n)
        self.invoke("-b", "41*4095 42", data=b"A" * 4095 + b"B", output=b"00000000\n")

    def test_hexdump_context(self):
        f = self.root / "file"
        f.write_bytes(b"XOS-XOS")
        self.invoke("-C2", "4f", f.name, output=b"0000000: 584f 532d 584f 53" + 24*b" " + b"XOS-XOS\n")
        self.invoke("-H", "41", data=b"A", output=b"stdin:0000000: 41" + 39*b" " + b"A\n")
        self.invoke("4141", data=b"AAAA", output=b"0000000: 4141 4141" + 32*b" " + b"AAAA\n")
        self.invoke("-A1", "58", data=b"XOS", status=2,
                    error=b"bgrep: context needs seekable input\n")
        self.invoke("-B2", "53", data=b"-" * 5000 + b"XOS",
                    output=b"0001388: 584f 53" + 34*b" " + b"XOS\n")

    def test_multiple_files(self):
        (self.root / "one").write_bytes(b"A")
        (self.root / "two").write_bytes(b"XOS-XOS")
        self.invoke("-Hc", "58", "one", "two", output=b"one:0\ntwo:2\n")
        self.invoke("-l", "58", "one", "two", output=b"two\n")
        self.invoke("-b", "-s1", "58", "two", output=b"00000004\n")
        self.invoke("-c", "58", "missing", "two", status=2, output=b"2\n",
                    error=b"bgrep: missing: regular file required\n")
        self.invoke("-c", "58", "two", ".", status=2, output=b"2\n",
                    error=b"bgrep: .: regular file required\n")

    def test_bad_patterns(self):
        for pattern, msg in [
                ("zz", "invalid 2-hex-digit byte value: zz"),
                ("41*0", "cannot repeat a group less than once!"),
                ("41*4097", "invalid or oversized group"),
                ("41*4096 41", "pattern too long"),
                ("()*2", "invalid or oversized group"),
                ("41*4294967297", "unable to parse group multiplier 4294967297"),
                ("41*" + "9"*32, "multiplier too long"),
                ('"abc', 'unmatched " in pattern string')]:
            self.invoke("-c", pattern, data=b"X", status=2, error=f"bgrep: {msg}\n".encode())
        self.invoke("-C4097", "41", status=2, error=b"bgrep: invalid byte count\n")
        self.invoke("-s2147483648", "41", status=2, error=b"bgrep: invalid byte count\n")
        self.invoke("-r", "41", status=2, error=b"invalid option or missing argument: -r\n")

    def test_io_errors(self):
        fd = os.open(self.root, os.O_RDONLY)
        try:
            result = subprocess.run([BINARY, "41"], cwd=self.root, stdin=fd,
                                    capture_output=True, timeout=5)
        finally:
            os.close(fd)
        self.assertEqual((result.returncode, result.stdout, result.stderr),
                         (2, b"", b"bgrep: read\n"))
        with open("/dev/full", "wb", buffering=0) as sink:
            result = subprocess.run([BINARY, "-c", "41"], cwd=self.root, input=b"A", stdout=sink,
                                    stderr=subprocess.PIPE, timeout=5)
        self.assertEqual((result.returncode, result.stderr), (2, b"bgrep: write failed\n"))

    def test_license(self):
        elf = BINARY.read_bytes()
        notice = elf[elf.index(b"Copyright 2009 Felix Domke"):].split(b"\0", 1)[0]
        self.assertEqual(hashlib.sha256(notice).hexdigest(),
                         "06fecfc275518af75058362145b4058d4301500da7a969003ff88cf9822c0bef")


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
    tests = unittest.defaultTestLoader.loadTestsFromTestCase(BgrepTool)
    result = unittest.TextTestRunner(verbosity=2 if opts.verbose else 1).run(tests)
    if not result.wasSuccessful():
        raise SystemExit(1)
