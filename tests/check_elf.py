# SPDX-License-Identifier: GPL-3.0-only
"""Offline CLI regression. Build ABI.ELF and LARGE.ELF as in docs/uart_elf.md."""

import os
from pathlib import Path
from struct import pack_into
import subprocess
import sys
from tempfile import TemporaryDirectory


ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT / "build"


def fixture(size=88, *, end=0x100058, osabi=0, ph_type=1, entry=0x100054, offset=0):
    # One executable PT_LOAD, four file-backed bytes and optional BSS.
    data = bytearray(size)
    data[:8] = b"\x7fELF\x01\x01\x01" + bytes([osabi])
    pack_into("<HHIIIIIHHHHHH", data, 16, 2, 3, 1, entry, 52, 0, 0, 52, 32, 1, 0, 0, 0)
    start = 0x100000 + offset
    pack_into("<IIIIIIII", data, 52, ph_type, offset, start, 0, 88 - offset, end - start, 5, 4096)
    data[84:88] = b"\xf4\r\n\x1a"  # Catch Windows text-mode reads.
    return data


def pie(size=88, *, end=0x58, origin=0, align=4096, entry=0x54):
    data = fixture(size)
    pack_into("<H", data, 16, 3)
    pack_into("<I", data, 24, entry)
    pack_into("<IIIIIIII", data, 52, 1, 0, origin, 0, 88, end - origin, 5, align)
    return data


def static_tls(alignment):
    image = fixture(124, end=0x10007c, entry=0x100074)
    pack_into("<H", image, 44, 2)
    pack_into("<I", image, 68, len(image))
    pack_into("<IIIIIIII", image, 84, 7, 120, 0x100078, 0, 4, 8, 4, alignment)
    return image


def check(directory, status, cases, gs_tls=False):
    result = subprocess.run([sys.executable, "-B", ROOT / "scripts/check_elf.py",
                             *(["--gs-tls"] if gs_tls else []), *[name for name, _, _ in cases]], cwd=directory,
                            capture_output=True, text=True, timeout=90)
    lines = result.stdout.splitlines()
    if result.returncode != status or len(lines) != 1 + len(cases):
        raise AssertionError((result.returncode, result.stdout, result.stderr))
    if "Layout only" not in lines[0] or "instruction or syscall" not in lines[0]:
        raise AssertionError(lines[0])
    for (name, expected, reason), line in zip(cases, lines[1:]):
        if not line.startswith(f"{expected} {ascii(name)} ") or reason not in line:
            raise AssertionError((name, expected, reason, line))
        if expected == "OK" and any(field not in line for field in
                                    ["entry=0x", "end=0x", "phdr=0x", "phnum=", "esp=0x"]):
            raise AssertionError(line)


def test(directory):
    abi = (BUILD / "ABI.ELF").read_bytes()
    large = (BUILD / "LARGE.ELF").read_bytes()
    if not (52 <= len(abi) <= 0x20000 < len(large) <= 0x300000):
        raise AssertionError("Build both UART probes before running the offline test")
    files = {
        "ABI test & probe.elf": abi,
        "LARGE.ELF": large,
        "linux.elf": fixture(osabi=3),
        "pie.elf": pie(),
        "pie-fits.elf": pie(0x20001, end=0x65fff0),
        "pie-overlap.elf": pie(0x20001, end=0x65fff1),
        "pie-origin.elf": pie(origin=4096, end=4096 + 88, entry=4096 + 84),
        "pie-align.elf": pie(align=0x200000),
        "pie-entry.elf": pie(entry=0xfff00054),
        "low.elf": fixture(0x20000, end=0x780000),
        "fits.elf": fixture(0x20001, end=0x75fff0),
        "overlap.elf": fixture(0x20001, end=0x75fff1),
        "maximum.elf": fixture(0x300000, end=0x480000),
        "oversize.elf": fixture(0x300001),
        "short.elf": bytes(51),
        "bad.elf": bytes(52),
        "osabi.elf": fixture(osabi=9),
        "tls.elf": fixture(ph_type=7),
        "static-tls.elf": static_tls(4),
        "unaligned-tls.elf": static_tls(3),
        "interp.elf": fixture(ph_type=3),
        "entry.elf": fixture(end=0x100060, entry=0x100058),
        "unmapped.elf": fixture(offset=84),
    }
    for name, data in files.items():
        (directory / name).write_bytes(data)
    stage = (0x780000 - len(large)) & ~15
    check(directory, 0, [
        ("ABI test & probe.elf", "OK", "stage=0x00040000 ceiling=0x00780000"),
        ("LARGE.ELF", "OK", f"stage={stage:#010x} ceiling={stage:#010x}"),
        ("linux.elf", "OK", "entry=0x00100054 end=0x00100058 phdr=0x00100034 phnum=1"),
        ("pie.elf", "OK", "entry=0x00100054 end=0x00100058 phdr=0x00100034 phnum=1"),
        ("pie-fits.elf", "OK", "entry=0x00100054 end=0x0075fff0"),
        ("low.elf", "OK", "end=0x00780000"),
        ("fits.elf", "OK", "stage=0x0075fff0 ceiling=0x0075fff0"),
        ("maximum.elf", "OK", "stage=0x00480000 ceiling=0x00480000"),
    ])
    cases = [
        ("overlap.elf", "REJECT", "ceiling=0x0075fff0 Invalid ELF memory range"),
        ("pie-overlap.elf", "REJECT", "ceiling=0x0075fff0 Invalid ELF memory range"),
        ("pie-origin.elf", "REJECT", "Invalid PIE origin"),
        ("pie-align.elf", "REJECT", "Invalid ELF alignment"),
        ("pie-entry.elf", "REJECT", "Invalid ELF entry"),
        ("oversize.elf", "REJECT", "Invalid ELF size"),
        ("short.elf", "REJECT", "Invalid ELF size"),
        ("bad.elf", "REJECT", "Expected a little-endian i386 ELF32 executable"),
        ("osabi.elf", "REJECT", "Unsupported ELF OSABI"),
        ("static-tls.elf", "REJECT", "Dynamic linking and TLS are unsupported"),
        ("tls.elf", "REJECT", "Dynamic linking and TLS are unsupported"),
        ("interp.elf", "REJECT", "Dynamic linking and TLS are unsupported"),
        ("entry.elf", "REJECT", "Invalid ELF entry"),
        ("unmapped.elf", "REJECT", "Linux requires mapped ELF program headers"),
        (".", "REJECT", "Expected a regular file"),
        ("missing.elf", "REJECT", "missing.elf"),
    ]
    if os.name == "nt":
        cases.append(("NUL", "REJECT", "device path"))
    cases.append(("linux.elf", "OK", "size=88"))
    check(directory, 1, cases)
    check(directory, 1, [
        ("static-tls.elf", "OK", "entry=0x00100074"),
        ("unaligned-tls.elf", "REJECT", "Invalid static TLS template"),
        ("interp.elf", "REJECT", "Dynamic linking and TLS are unsupported"),
    ], gs_tls=True)
    if {path.name: path.read_bytes() for path in directory.iterdir()} != files:
        raise AssertionError("Input files changed")


if __name__ == "__main__":
    with TemporaryDirectory(dir=BUILD, prefix="test_check_elf_") as work:
        test(Path(work))
    print("XILIANOS ELF PREFLIGHT PASS")
