# SPDX-License-Identifier: GPL-3.0-only
"""Run the ported Linux i386 hexd under WSL using private input files."""
import argparse
import hashlib
import os
from pathlib import Path
import select
import subprocess
import tty
import tempfile
import unittest

BINARY = Path(__file__).resolve().parents[1] / "build/makepkg_hexd.elf"

def row(offset, data, width, group=8):
    # hexd uses a Windows-1252 display column. Omit non-printing characters.
    digits, text = "", ""
    for i in range(width):
        if group and not i % group:
            digits += " "
            text += " "
        if i >= len(data):
            digits += "   "
            text += " "
            continue
        digits += f" {data[i]:02x}"
        glyph = data[i:i+1].decode("cp1252", "replace")
        text += "." if not glyph.isprintable() or glyph == "\ufffd" else glyph
    return f"{offset >> 12:5x}{offset & 4095:03x}{digits} {text}\n".encode()


class HexdTool(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="xos-hexd-")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.file = self.root / "msg"
        self.file.write_bytes(b"XOS!")

    def invoke(self, *args, data=b"", status=0, output=b"", error=b"", colors=None):
        env = {"LANG": "C"}
        if colors is not None:
            env["HEXD_COLORS"] = colors
        result = subprocess.run([BINARY, *args], cwd=self.root, env=env, input=data,
                                capture_output=True, timeout=5)
        self.assertEqual((result.returncode, result.stdout, result.stderr),
                         (status, output, error), args)

    def test_license(self):
        elf = BINARY.read_bytes()
        notice = elf[elf.index(b"Copyright (C) 2013 Jonas "):].split(b"\0", 1)[0]
        self.assertEqual(hashlib.sha256(notice).hexdigest(),
                         "1b4b574e7d002e2fa89f82922b59186fd8194cc4c2e75cc61448c6cffec74dd7")

    def test_board_examples(self):
        self.invoke("-p", "-w4", "msg", output=b"    0000  58 4f 53 21  XOS!\n")
        self.invoke("-p", "-w4", "-r11+4", data=b"Sweetmorn, Chaos 1, 3192 YOLD\n",
                    output=b"    000b  43 68 61 6f  Chao\n")
        self.assertEqual(self.file.read_bytes(), b"XOS!")

    def test_byte_table(self):
        data = bytes(range(256))
        self.invoke(data=data, output=b"".join(row(i, data[i:], 16) for i in range(0, 256, 16)))
        self.invoke("-w256", "-g0", data=data, output=row(0, data, 256, 0))
        self.invoke("-w4", "-g2", "-r1+3", data=b"abcdefg",
                    output=b"    0001  62 63  64     bc d \n")

    def test_ranges(self):
        data = bytes(range(256)) * 17
        self.file.write_bytes(data)
        for spec, start, end in [("0xFFF+0x5", 4095, 4100), ("010-013", 8, 11),
                                 ("-3", 0, 3), ("4350-", 4350, len(data)),
                                 ("2+0", 2, 2), ("7000-", 7000, 7000)]:
            expected = b"".join(row(i, data[i:end], 4) for i in range(start, end, 4))
            self.invoke("-w4", "-r", spec, "msg", output=expected)
            self.invoke("-w4", "-r", spec, data=data, output=expected)
        self.assertEqual(self.file.read_bytes(), data)

    def test_repeated_rows(self):
        data = b"xyxyxyZZ"
        self.invoke("-w2", data=data,
                    output=b"    0000  78 79  xy\n       *\n    0006  5a 5a  ZZ\n")
        self.invoke("-w2", "-v", data=data,
                    output=b"".join(row(i, data[i:], 2) for i in range(0, 8, 2)))
        self.invoke("-w2", data=b"aaa", output=row(0, b"aa", 2) + row(2, b"a", 2))

    def test_colors(self):
        data = b"\x00\x01A\x80\xff"
        self.invoke("-w5", "-P", data=data,
                    colors="zero=31 low=32 printable=1;34 high=33 all=38;5;88",
                    output=(b"    0000 \x1b[31m 00\x1b[32m 01\x1b[1;34m 41\x1b[33m 80"
                            b"\x1b[38;5;88m ff  \x1b[31m.\x1b[32m.\x1b[1;34mA"
                            b"\x1b[33m\xe2\x82\xac\x1b[38;5;88m\xc3\xbf\x1b[m\n"))
        self.invoke("-w5", "-Pp", data=data, colors="zero=31", output=row(0, data, 5))
        self.invoke("-w1", "-P", data=b"\0", colors="zero=31 bad high=\x1b[2J",
                    output=b"    0000 \x1b[31m 00  .\x1b[m\n",
                    error=b"hexd: invalid HEXD_COLORS property\n" * 2)
        self.invoke(colors="x"*513, error=b"hexd: HEXD_COLORS too long\n")

    def test_tty_default(self):
        master, slave = os.openpty()
        self.addCleanup(os.close, master)
        self.addCleanup(os.close, slave)
        tty.setraw(slave)
        result = subprocess.run([BINARY, "-w1"], cwd=self.root, env={}, input=b"\0",
                                stdout=slave, stderr=subprocess.PIPE, timeout=5)
        self.assertEqual((result.returncode, result.stderr), (0, b""))
        self.assertTrue(select.select([master], [], [], 2)[0])
        self.assertEqual(os.read(master, 256), b"    0000 \x1b[38;5;238m 00  .\x1b[m\n")

    def test_number_errors(self):
        for opt, msg in [("-w0", "width must be 1..256"), ("-w257", "width must be 1..256"),
                         ("-g-1", "invalid group size"), ("-w12x", "width must be 1..256"),
                         ("-r0x7fffffff+1", "range too large"), ("-r2147483648-", "number too large"),
                         ("-r1+0x", "invalid end/size value in range 1+0x"),
                         ("-r08-9", "invalid start value in range 08-9"),
                         ("-r6-2", "end was less than start in range 6-2")]:
            self.invoke(opt, status=1, error=f"hexd: {msg}\n".encode())

    def test_file_errors(self):
        os.mkfifo(self.root / "fifo")
        for path in (".", "fifo", "/dev/zero"):
            self.invoke(path, status=1, error=f"hexd: {path}: Invalid argument\n".encode())
        self.invoke("-w4", "missing", "msg", status=1,
                    output=b"\n====> msg <====\n" + row(0, b"XOS!", 4),
                    error=b"hexd: missing: No such file or directory\n")
        with open("/dev/full", "wb", buffering=0) as sink:
            result = subprocess.run([BINARY, "msg"], cwd=self.root, stdout=sink,
                                    stderr=subprocess.PIPE, timeout=5)
            self.assertEqual((result.returncode, result.stderr), (1, b"hexd: write failed\n"))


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
    tests = unittest.defaultTestLoader.loadTestsFromTestCase(HexdTool)
    result = unittest.TextTestRunner(verbosity=2 if opts.verbose else 1).run(tests)
    if not result.wasSuccessful():
        raise SystemExit(1)
