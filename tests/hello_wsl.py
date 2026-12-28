# SPDX-License-Identifier: GPL-3.0-only
"""Run the genuine makepkg payload with a Linux kernel as the ABI reference."""
from hashlib import sha256
from pathlib import Path
import subprocess
import unittest

PROGRAM = Path(__file__).resolve().parents[1] / "build/makepkg_hello.elf"


def run(*args, stdout=subprocess.PIPE):
    return subprocess.run(["hello", *args], executable=PROGRAM, stdin=subprocess.DEVNULL,
                          stdout=stdout, stderr=subprocess.PIPE, timeout=5)


class Hello(unittest.TestCase):
    def test_greetings(self):
        for args, text in [
            ([], "Hello, world!"), (["-t"], "hello, world"),
            (["-g", "XilianOS"], "XilianOS"), (["--greeting=FPGA"], "FPGA"),
            (["-g", "a", "--traditional"], "hello, world"),
            (["-t", "-g", "z" * 2048], "z" * 2048),
        ]:
            with self.subTest(args=args[:1]):
                result = run(*args)
                self.assertEqual((result.returncode, result.stdout, result.stderr),
                                 (0, text.encode("ascii") + b"\n", b""))

    def test_information(self):
        for option, prefix in [("--help", b"Usage: hello [OPTION]...\n"),
                               ("--version", b"hello (GNU Hello) 2.12.3\n")]:
            result = run(option)
            self.assertEqual((result.returncode, result.stderr), (0, b""))
            self.assertTrue(result.stdout.startswith(prefix))

    def test_bad_arguments(self):
        for args in [["-g"], ["--bogus"], ["unexpected"]]:
            result = run(*args)
            self.assertEqual((result.returncode, result.stdout), (1, b""))
            self.assertTrue(result.stderr.endswith(b"Try 'hello --help' for more information.\n"))

    def test_failed_write(self):
        with open("/dev/full", "wb", buffering=0) as full:
            for args in [[], ["--version"], ["--help"]]:
                result = run(*args, stdout=full)
                self.assertEqual((result.returncode, result.stderr), (1, b"hello: write error\n"))


if __name__ == "__main__":
    print("makepkg_hello.elf SHA256", sha256(PROGRAM.read_bytes()).hexdigest())
    unittest.main()
