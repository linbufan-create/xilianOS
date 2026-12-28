# SPDX-License-Identifier: GPL-3.0-only
"""Run the pinned ddate port under Linux i386 with explicit Gregorian dates."""
import argparse
import hashlib
from datetime import date, timedelta
from pathlib import Path
import subprocess
import unittest

BINARY = Path(__file__).resolve().parents[1] / "build/makepkg_ddate.elf"


DAYS = ["Sweetmorn", "Boomtime", "Pungenday", "Prickle-Prickle", "Setting Orange"]
SEASONS = ["Chaos", "Discord", "Confusion", "Bureaucracy", "The Aftermath"]
USAGE = b"usage: ddate [+format] day month year\n"


class DdateTool(unittest.TestCase):
    def invoke(self, *args, status=0, output=b"", error=b""):
        result = subprocess.run([BINARY, *args], stdin=subprocess.DEVNULL,
                                capture_output=True, timeout=5)
        self.assertEqual((result.returncode, result.stdout, result.stderr),
                         (status, output, error), args)

    def test_board_dates(self):
        self.invoke("29", "2", "2024", output=b"St. Tib's Day, 3190 YOLD\n")
        self.invoke("1", "1", "2026", output=b"Sweetmorn, Chaos 1, 3192 YOLD\n")
        self.invoke("31", "12", "1999", output=b"Setting Orange, The Aftermath 73, 3165 YOLD\n")

    def test_season_boundaries(self):
        # Leap day is outside the 365-day count. Use a non-leap reference
        # calendar to supply month/day pairs around each 73-day boundary.
        for year in (1, 1900, 2000, 2024, 9999):
            for i in (0, 58, 59, 72, 73, 145, 146, 218, 219, 291, 292, 364):
                with self.subTest(year=year, index=i):
                    ref = date(2001, 1, 1) + timedelta(days=i)
                    label = f"{DAYS[i % 5]}, {SEASONS[i // 73]} {i % 73 + 1}, {year + 1166} YOLD\n"
                    self.invoke(str(ref.day), str(ref.month), str(year), output=label.encode())

    def test_formats(self):
        self.invoke("+%a-%b-%e-%H-%Y", "5", "1", "2024", output=b"SO-Chs-5th-Mungday-3190\n")
        self.invoke("+%d%N%n%H", "19", "2", "2024", output=b"50\nChaoflux\n")
        self.invoke("+%e%N%n%H", "11", "1", "2024", output=b"11th\n")
        self.invoke("+%e%t%Y", "21", "1", "2024", output=b"21st\t3190\n")
        self.invoke("+%X", "1", "1", "8661", output=b"185\n")
        self.invoke("+" + "%A"*24, "5", "1", "2024", output=b"Setting Orange"*24 + b"\n")

    def test_leap_format(self):
        for fmt in ("+%A", "+%A-%B-%d", "+%{%a-%b-%e%}"):
            self.invoke(fmt, "29", "2", "2000", output=b"St. Tib's Day\n")
        self.invoke("+day=%e", "29", "2", "2000", output=b"day=St. Tib's Day\n")
        self.invoke("+%Y", "29", "2", "2000", output=b"3166\n")

    def test_invalid_dates(self):
        for args in ("0 1 2025", "31 4 2024", "29 2 2023", "29 2 1900", "31 13 2025",
                     "1 1 0", "1 1 10000", "1 1 2147483648", "9x 1 1999", "1 2 -1"):
            self.invoke(*args.split(), status=255, output=b"Invalid date -- out of range\n")

    def test_usage(self):
        for fmt in ("+%.", "+%?", "+%{", "+%}", "+%A%{%a%}", "+%{%A%}%a", "+%{%{%}%}",
                    "+%", "+" + "%B"*25):
            self.invoke(fmt, "29", "2", "2024", status=1, error=USAGE)
        self.invoke(status=1, error=USAGE)
        self.invoke("1", "1", status=1, error=USAGE)
        self.invoke("+%Y", status=1, error=USAGE)

    def test_output_failure(self):
        with open("/dev/full", "wb", buffering=0) as sink:
            result = subprocess.run([BINARY, "1", "1", "2024"], stdout=sink,
                                    stderr=subprocess.PIPE, timeout=5)
        self.assertEqual(result.returncode, 1)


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
    tests = unittest.defaultTestLoader.loadTestsFromTestCase(DdateTool)
    result = unittest.TextTestRunner(verbosity=2 if opts.verbose else 1).run(tests)
    if not result.wasSuccessful():
        raise SystemExit(1)
