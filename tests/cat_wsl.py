# SPDX-License-Identifier: GPL-3.0-only
"""Check the Linux i386 cat ELF against byte-exact fixtures in private WSL directories."""
import argparse
from hashlib import sha256
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

BINARY = Path(__file__).resolve().parents[1] / "build/makepkg_cat.elf"


class CatTool(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="xos-cat-tool-")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.inputs = {}

    def create(self, name, data):
        path = self.root / name
        path.write_bytes(data)
        self.inputs[path] = (path.stat().st_ino, data)
        return path

    def invoke(self, *args, status=0, output=b"", error=b"", stdout=subprocess.PIPE):
        p = subprocess.run([BINARY, *args], cwd=self.root, timeout=5, stdin=subprocess.DEVNULL,
                           stdout=stdout, stderr=subprocess.PIPE)
        self.assertEqual((p.returncode, p.stdout, p.stderr), (status, output, error), args)
        for path, original in self.inputs.items():
            self.assertEqual((path.stat().st_ino, path.read_bytes()), original)

    def test_byte_stream(self):
        # NULs, CR/LF and high bytes span full reads and a short final block.
        data = bytes(range(256)) * 17 + b"\0tail"
        full = self.create("large file", data)
        self.create("empty", b"")
        self.create("exact", data[:512])
        self.create("-literal", b"end")
        self.invoke("empty")
        self.invoke(full, "empty", "exact", "./-literal", output=data + data[:512] + b"end")

    def test_failed_inputs_do_not_skip_later_files(self):
        self.create("a", b"prefix")
        self.create("b", b"suffix")
        self.invoke("a", "absent", ".", "b", status=1, output=b"prefixsuffix",
                    error=b"cat: absent: cannot stat file\ncat: .: regular file required\n")
        self.assertFalse((self.root / "absent").exists())

    def test_nonregular_inputs(self):
        os.mkfifo(self.root / "pipe")
        for path in ("pipe", "/dev/null", "/dev/zero"):
            self.invoke(path, status=1, error=f"cat: {path}: regular file required\n".encode())

    def test_usage(self):
        self.create("a", b"do not emit partial output")
        for args in ((), ("-",), ("",), ("-n", "a"), ("a", "-")):
            self.invoke(*args, status=2, error=b"Usage: cat FILE...\n")

    def test_output_failure_stops_processing(self):
        self.create("a", b"no space")
        with open("/dev/full", "wb") as sink:
            self.invoke("a", "missing", status=1, output=None, stdout=sink,
                        error=b"cat: write failed\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("elf", type=Path, nargs="?", default=BINARY)
    parser.add_argument("-v", "--verbose", action="store_true")
    opts = parser.parse_args()
    BINARY = opts.elf.resolve(strict=True)
    print(BINARY.name, "SHA256", sha256(BINARY.read_bytes()).hexdigest(), flush=True)
    tests = unittest.defaultTestLoader.loadTestsFromTestCase(CatTool)
    result = unittest.TextTestRunner(verbosity=2 if opts.verbose else 1).run(tests)
    if not result.wasSuccessful():
        raise SystemExit(1)
    print("XILIANOS CAT TOOL WSL PASS")
