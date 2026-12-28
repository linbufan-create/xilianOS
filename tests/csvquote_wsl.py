# SPDX-License-Identifier: GPL-3.0-only
"""Run the pinned csvquote port under Linux i386 using temporary inputs."""
import argparse
import csv
import hashlib
from io import StringIO
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

BINARY = Path(__file__).resolve().parents[1] / "build/makepkg_csvquote.elf"


class CsvquoteTool(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory(prefix="xos-csvquote-")
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)

    def invoke(self, *args, data=b"", status=0, output=b"", error=b""):
        result = subprocess.run([BINARY, *args], cwd=self.root, input=data,
                                capture_output=True, timeout=5)
        self.assertEqual((result.returncode, result.stdout, result.stderr),
                         (status, output, error), args)
        return result.stdout

    def test_board_file(self):
        file = self.root / "csv"
        original = b"1,Qa,bQ"
        file.write_bytes(original)
        encoded = self.invoke("-q", "Q", "csv", output=b"1,Qa\x1fbQ")
        self.invoke("-u", data=encoded, output=original)
        self.invoke("-u", "csv", output=original)
        self.invoke("-qQ", data=original + b"\n", output=encoded + b"\n")
        self.assertEqual(file.read_bytes(), original)

    def test_stdin(self):
        original = b'1,"a,b\nc","d""e,f"\r\n2,"",plain\r\n'
        expected = b'1,"a\x1fb\x1ec","d""e\x1ff"\r\n2,"",plain\r\n'
        self.invoke(data=original, output=expected)
        self.invoke("-u", "-s", data=original, output=expected)
        self.invoke("-u", data=expected, output=original)
        self.invoke()
        # The upstream format reserves two marker bytes. Undo always decodes
        # both of them, including markers in an otherwise unquoted stream.
        self.invoke("-u", data=b"a\x1fb\x1ec", output=b"a,b\nc")

    def test_custom_separators(self):
        original = b"1;'a;b|c'|2;'d;e'|"
        encoded = b"1;'a\x1fb\x1ec'|2;'d\x1fe'|"
        options = ["-d", ";", "-r", "|", "-q", "'"]
        self.invoke(*options, data=original, output=encoded)
        self.invoke("-u", *options, data=encoded, output=original)
        self.invoke("-t", data=b'1\t"x\ty,z"\n', output=b'1\t"x\x1fy,z"\n')

    def test_buffer_boundaries(self):
        # The first of two escaped quotes ends exactly at the 4 KiB boundary.
        for n in (4093, 4094, 4095, 8190):
            prefix = b'"' + b'a' * n
            original = prefix + b'"",b\nc",d\n'
            encoded = prefix + b'""\x1fb\x1ec",d\n'
            self.invoke(data=original, output=encoded)
            self.invoke("-u", data=encoded, output=original)

    def test_file_sequence(self):
        # Like one concatenated stream, quoting can span input files.
        (self.root / "one").write_bytes(b'1,"a')
        (self.root / "-two").write_bytes(b',b"\n')
        self.invoke("--", "one", "-two", data=b"ignored", output=b'1,"a\x1fb"\n')
        self.invoke("one", "missing", status=1, output=b'1,"a',
                    error=b"csvquote: failed to open file missing\n")

    def test_csv_writer(self):
        text = StringIO(newline="")
        writer = csv.writer(text, lineterminator="\r\n", quoting=csv.QUOTE_ALL)
        expected = []
        fields = ["", "XilianOS", "a,b", 'b"",c', "\n", "A\r\nB", "\u661f,\u7483"]
        for left in fields:
            for right in fields:
                writer.writerow([left, right])
                quoted = [s.replace('"', '""').replace(",", "\x1f").replace("\n", "\x1e")
                          for s in (left, right)]
                expected.append('"' + '","'.join(quoted) + '"\r\n')
        original = text.getvalue().encode("utf-8")
        encoded = self.invoke(data=original, output="".join(expected).encode("utf-8"))
        self.invoke("-u", data=encoded, output=original)

    def test_bad_options(self):
        for args in [["-q"], ["--version"], ["--help"], ["-d", ""], ["-r", "ab"], ["-q", "\u03c0"]]:
            result = subprocess.run([BINARY, *args], cwd=self.root, input=b"data",
                                    capture_output=True, timeout=5)
            self.assertEqual((result.returncode, result.stdout), (1, b""), args)
            self.assertIn(b"Usage: ", result.stderr)

    def test_bad_io(self):
        os.mkfifo(self.root / "fifo")
        for name in (".", "fifo", "/dev/zero", "absent"):
            self.invoke(name, status=1, error=f"csvquote: failed to open file {name}\n".encode())
        fd = os.open(self.root, os.O_RDONLY | os.O_DIRECTORY)
        try:
            result = subprocess.run([BINARY], cwd=self.root, stdin=fd,
                                    capture_output=True, timeout=5)
        finally:
            os.close(fd)
        self.assertEqual((result.returncode, result.stdout), (1, b""))
        self.assertIn(b"csvquote: read failed\n", result.stderr)
        with open("/dev/full", "wb", buffering=0) as sink:
            result = subprocess.run([BINARY], cwd=self.root, input=b"data", stdout=sink,
                                    stderr=subprocess.PIPE, timeout=5)
        self.assertEqual(result.returncode, 1)
        self.assertIn(b"csvquote: failed to write 4 bytes\n", result.stderr)

    def test_mit_notice(self):
        elf = BINARY.read_bytes()
        notice = elf[elf.index(b"The MIT License (MIT)\n\nCopyright (c) 2013 Dan Brown"):].split(b"\0", 1)[0]
        self.assertEqual(hashlib.sha256(notice).hexdigest(),
                         "80b20b52f1c5466d551b0646a7b3bc33d3832b7944f32858eccc48802bb05d93")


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
    tests = unittest.defaultTestLoader.loadTestsFromTestCase(CsvquoteTool)
    result = unittest.TextTestRunner(verbosity=2 if opts.verbose else 1).run(tests)
    if not result.wasSuccessful():
        raise SystemExit(1)
