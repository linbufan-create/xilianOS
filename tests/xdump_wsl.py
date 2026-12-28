# SPDX-License-Identifier: GPL-3.0-only
"""Run the ported Linux i386 xdump under WSL using private input files."""
import argparse
import hashlib
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

BINARY = Path(__file__).resolve().parents[1] / "build/makepkg_xdump.elf"
CONFIG_DUMP = (
    b"00000000  5b 6f  70 74  |[opt|\n"
    b"00000004  69 6f  6e 73  |ions|\n"
    b"00000008  5d 0a         |].|\n"
    b"0000000a\n"
)


class XdumpTool(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="xos-xdump-")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.file = self.root / "pm.conf"
        self.file.write_bytes(b"[options]\n")

    def invoke(self, *args, data=b"", status=0, output=b"", error=b""):
        result = subprocess.run([BINARY, *args], cwd=self.root, input=data,
                                capture_output=True, timeout=5)
        self.assertEqual((result.returncode, result.stdout, result.stderr),
                         (status, output, error), args)

    def test_binary_license(self):
        elf = BINARY.read_bytes()
        self.assertEqual(elf[:6], b"\x7fELF\x01\x01")
        self.assertEqual(elf[16:20], b"\x02\x00\x03\x00")  # ET_EXEC, EM_386
        notice = elf[elf.index(b"MIT License\n\nCopyright (c) 2021 Gustavo Costa\n"):]
        self.assertEqual(hashlib.sha256(notice.split(b"\0", 1)[0]).hexdigest(),
                         "a26531ee3ee8f9e12415618e04293813c4f248e4f8bc759c6ae0fb89ec3560a8")

    def test_config_file(self):
        self.invoke("-w", "4", "pm.conf", output=CONFIG_DUMP)
        self.assertEqual(self.file.read_bytes(), b"[options]\n")

    def test_binary_and_grouping(self):
        data = bytes(range(256))
        self.file.write_bytes(data)
        rows = []
        for offset in range(0, len(data), 16):
            line = data[offset:offset + 16]
            text = bytes(b if 32 <= b < 127 else 46 for b in line)
            rows.append(b"%08x  %s  %s  |%s|\n" % (
                offset, line[:8].hex(" ").encode(), line[8:].hex(" ").encode(), text))
        self.invoke(self.file, output=b"".join(rows) + b"00000100\n")
        self.invoke("-w4", "-g1", "-s126", "-n3", self.file,
                    output=b"0000007e  7e  7f  80      |~..|\n00000081\n")
        self.invoke("-w256", "-g256", self.file,
                    output=b"00000000  " + data.hex(" ").encode() + b"  |" +
                    b"." * 32 + data[32:127] + b"." * 129 + b"|\n00000100\n")
        self.assertEqual(self.file.read_bytes(), data)

    def test_skip_pipe_and_eof(self):
        self.invoke("-w1", "-s2", "-n1", data=b"a\nZy",
                    output=b"00000002  5a  |Z|\n00000003\n")
        self.invoke("-s99", "pm.conf", output=b"0000000a\n")
        self.invoke("-n0", "pm.conf")
        self.invoke("-s99", data=b"hi", output=b"00000002\n")
        self.invoke(output=b"00000000\n")

    def test_multiple_files(self):
        (self.root / "-empty").touch()
        self.invoke("-w4", "--", "-empty", "pm.conf",
                    output=b"-empty:\n00000000\n\npm.conf:\n" + CONFIG_DUMP)
        self.invoke("-w4", "missing", "pm.conf", status=1,
                    output=b"pm.conf:\n" + CONFIG_DUMP,
                    error=b'xdump: cannot open "missing": No such file or directory\n')

    def test_numeric_guards(self):
        for value in ("", "0", "257", "-1", " 8", "1x", "2147483648", "9" * 64):
            self.invoke("-w", value, "pm.conf", status=1,
                        error=b"xdump: width must be 1..256\n")
        for arg, value in (("-s", "1a"), ("-n", "-1"), ("-g", "2147483648")):
            self.invoke(arg, value, "pm.conf", status=1,
                        error=b'xdump: cannot convert "%s" to long int\n' % value.encode())
        self.invoke("-w", status=1, error=b"invalid option or missing argument: -w\n")

    def test_non_regular_and_write_failure(self):
        os.mkfifo(self.root / "fifo")
        for path in (".", "/dev/zero", "fifo"):
            self.invoke(path, status=1,
                        error=b'xdump: cannot open "%s": Invalid argument\n' % path.encode())
        with open("/dev/full", "wb") as sink:
            result = subprocess.run([BINARY, self.file], cwd=self.root,
                                    stdin=subprocess.DEVNULL, stdout=sink,
                                    stderr=subprocess.PIPE, timeout=5)
        self.assertEqual((result.returncode, result.stderr), (1, b"xdump: write failed\n"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("elf", type=Path, nargs="?", default=BINARY)
    parser.add_argument("-v", "--verbose", action="store_true")
    opts = parser.parse_args()
    BINARY = opts.elf.resolve(strict=True)
    tests = unittest.defaultTestLoader.loadTestsFromTestCase(XdumpTool)
    result = unittest.TextTestRunner(verbosity=2 if opts.verbose else 1).run(tests)
    if not result.wasSuccessful():
        raise SystemExit(1)
