# SPDX-License-Identifier: GPL-3.0-only
"""Run the pinned grepcidr port under Linux i386 using temporary inputs."""
import argparse
import hashlib
import ipaddress
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

BINARY = Path(__file__).resolve().parents[1] / "build/makepkg_grepcidr.elf"


class GrepcidrTool(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory(prefix="xos-grepcidr-")
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)

    def invoke(self, *args, data=b"", status=0, output=b"", error=b""):
        result = subprocess.run([BINARY, *args], cwd=self.root, input=data,
                                capture_output=True, timeout=5)
        self.assertEqual((result.returncode, result.stdout, result.stderr),
                         (status, output, error), args)

    def test_board_file(self):
        (self.root / "ip").write_bytes(b"192.0.2.7")
        self.invoke("-c", "192.0.2.0/24", "ip", output=b"1\n")
        self.invoke("-c", "203.0.113.0/24", "ip", output=b"0\n", status=1)
        self.invoke("192.0.2.7", "ip", output=b"192.0.2.7")
        self.assertEqual((self.root / "ip").read_bytes(), b"192.0.2.7")

    def test_lines(self):
        a = b"doc 192.0.2.7 and 192.0.2.8\n"
        b = b"203.0.113.8 other\n"
        c = b"192.0.2.9 local\n"
        d = b"[options]\n"
        lines = a + b + c + d
        block = "192.0.2.0/24"
        self.invoke(block, data=lines, output=a+c)
        self.invoke("-x", block, data=lines, output=c)
        self.invoke("-i", block, data=lines, output=b+d)
        self.invoke("-v", block, data=lines, output=b)
        self.invoke("-ce", block, data=lines, output=b"2\n")
        self.invoke("-ic", block, data=d, output=b"1\n")
        self.invoke("192.0.2.8-192.0.2.9", data=lines, output=a+c)
        self.invoke("192.0.2.9,203.0.113.8", data=lines, output=b+c)
        self.invoke("-s", "192.0.2.7/24", data=lines, status=1,
                    error=b"grepcidr: Not a valid pattern: 192.0.2.7/24\n")

    def test_ipv6(self):
        good = (b"2001:db8::7\n2001:0DB8:0:0:0:0:0:8\n"
                b"2001:db8:1:2::192.0.2.7\n2001:db8::\n")
        bad = (b"2001:db8::abcd::7\n2001:db8::1:2:3:4:5:6\n2001:db8:1:2\n"
               b"2001:db8::00321\n2001:db8::192.0.2.999\n2001:db8::01.2.3.4\n")
        self.invoke("-x", "2001:db8::/32", data=good+bad, output=good)
        self.invoke("-x", "2001:db8::/128", data=good, output=b"2001:db8::\n")
        self.invoke("-x", "::/0", data=good+bad, output=good)
        self.invoke("-x", "::ffff:192.0.2.7", data=b"::ffff:c000:207\n",
                    output=b"::ffff:c000:207\n")

    def test_masks(self):
        for address in ("192.0.2.7", "2001:db8:1:2:3:4:5:6"):
            point = ipaddress.ip_address(address)
            for prefix in (0, 1, 7, 8, 9, point.max_prefixlen-1, point.max_prefixlen):
                with self.subTest(address=address, prefix=prefix):
                    block = ipaddress.ip_network((point, prefix), strict=False)
                    lines = [point, block.network_address, block.broadcast_address,
                             type(point)(int(point) ^ 1), type(point)(int(point) ^ (1 << 7))]
                    content = "".join(f"{ip}\n" for ip in lines).encode()
                    expected = "".join(f"{ip}\n" for ip in lines if ip in block).encode()
                    self.invoke("-xs", str(block), data=content, output=expected)

    def test_pattern_growth(self):
        # Both pattern lists exceed their initial 64 entries. The extra
        # pattern overlaps a few individual records after heap sort.
        patterns = ["# test patterns", "", "192.0.2.4/30"]
        for n in reversed(range(0, 200, 2)):
            patterns.extend([f"192.0.2.{n}", f"2001:db8::{n:x}"])
        (self.root / "patterns").write_text("\n".join(patterns)+"\n")
        data = b"192.0.2.5\n192.0.2.103\n192.0.2.150\n2001:db8::c6\n2001:db8::c5\n"
        self.invoke("-f", "patterns", data=data, output=b"192.0.2.5\n192.0.2.150\n2001:db8::c6\n")
        for name in ("a", "b"):
            (self.root / name).write_bytes(b"192.0.2.5\n")
        self.invoke("-f", "patterns", "a", "b", output=b"a:192.0.2.5\nb:192.0.2.5\n")

    def test_unterminated(self):
        for total in [510, 511, 512, 1023, 1024, 2047]:
            line = b"a" * (total - 10) + b" 192.0.2.7"
            self.invoke("192.0.2.7", data=line, output=line)

    def test_errors(self):
        self.invoke("192.0.2.0/24", "missing", status=2,
                    error=b"grepcidr: missing: No such file or directory\n")
        os.mkfifo(self.root / "fifo")
        for name in (".", "fifo", "/dev/zero"):
            result = subprocess.run([BINARY, "192.0.2.0/24", name], cwd=self.root,
                                    input=b"", capture_output=True, timeout=5)
            self.assertEqual((result.returncode, result.stdout), (2, b""))
            self.assertIn(name.encode(), result.stderr)
        fd = os.open(self.root, os.O_RDONLY | os.O_DIRECTORY)
        try:
            result = subprocess.run([BINARY, "192.0.2.7"], cwd=self.root, stdin=fd,
                                    capture_output=True, timeout=5)
        finally:
            os.close(fd)
        self.assertEqual((result.returncode, result.stdout, result.stderr),
                         (2, b"", b"grepcidr: read failed\n"))
        with open("/dev/full", "wb", buffering=0) as sink:
            result = subprocess.run([BINARY, "192.0.2.7"], cwd=self.root, input=b"192.0.2.7",
                                    stdout=sink, stderr=subprocess.PIPE, timeout=5)
        self.assertEqual((result.returncode, result.stderr), (2, b"grepcidr: write failed\n"))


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
    tests = unittest.defaultTestLoader.loadTestsFromTestCase(GrepcidrTool)
    result = unittest.TextTestRunner(verbosity=2 if opts.verbose else 1).run(tests)
    if not result.wasSuccessful():
        raise SystemExit(1)
