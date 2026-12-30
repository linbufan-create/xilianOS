# SPDX-License-Identifier: GPL-3.0-only
"""Exercise compact compiler diagnostics, options and virtual SDK includes."""
import argparse
from pathlib import Path
import sys

from boot_i386 import IMAGE, boot
from uart_elf import cases, packets, transfer

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "ports/aur/tinycc"))
import compact


def run(tools):
    for invalid in ("rep stos DWORD PTR es:[edi],eax", "fldz", "bsr eax,eax", "sahf",
                    "shld eax,edx,0x4", "lock cmpxchg DWORD PTR [ecx],ebx", "mov cr3,eax",
                    "xchg DWORD PTR [ecx],ebx", "mov eax,fs:0x20", "(bad)"):
        assert not compact.supported(invalid), invalid
    compact.audit(tools / "xtcc.elf")
    compiler = (tools / "xtcc.elf").read_bytes()
    stage = (tools / "stage.elf").read_bytes()
    assert stage.count(compiler) == 1, "compiler and SDK mismatch"
    transfer(stage, "ELF OK\r\nTinyCC SDK ready\r\nExit 0")
    cases.extend([
        ("cd /ram", "OK"),
        ("mkdir dep", "OK"),
        ("write dep/foo.h int n=NUM+ONE;", "OK"),
        ("write main.c #include <foo.h>", "OK"),
        ("write use.c extern int n;int main(){return n;}", "OK"),
        ("linux /ram/xtcc -c /ram/f.o -I/ram/dep -DNUM=41 -DONE main.c", "Object OK\r\nExit 0"),
        ("linux /ram/xtcc /ram/demo f.o use.c", "Linked ELF32\r\nExit 0"),
        ("linux /ram/demo", "Exit 42"),
        ("write large.c int main(){return 18446744073709551615ULL%97;}", "OK"),
        ("linux /ram/xtcc /ram/large large.c", "Linked ELF32\r\nExit 0"),
        ("linux /ram/large", f"Exit {(2**64 - 1) % 97}"),
        ("write sdk.c #include <stdint.h>", "OK"),
        ("linux /ram/xtcc -c /ram/sdk.o sdk.c", "Object OK\r\nExit 0"),
        ("ls /ram/inc", "Not found"),
    ])
    for flag in ("-Idep", "-I/ram/../bad", "-D2NAME", "-D", "-fpretend"):
        cases.append((f"linux /ram/xtcc /ram/z {flag} use.c", "Invalid compiler option\r\nExit 2"))
    # The Tang kernel has no RTC. Do not consume uninitialised time data.
    for name in ("__TIME__", "__DATE__"):
        cases.extend([
            ("write clock.c char stamp[]=" + name + ";", "OK"),
            ("linux /ram/xtcc -c /ram/c.o clock.c",
             "clock.c:1: error: UTC clock unavailable for date/time macro\r\nExit 1"),
            ("ls /ram/c.o", "Not found"),
            ("rm clock.c", "OK"),
        ])
    for source in ("float a;", "double a;", "long double a;", "int a=1e3;",
                   "int a=0x1p2;", "int a=.5;", "int a=1.0f;"):
        cases.extend([
            ("write bad.c " + source, "OK"),
            ("linux /ram/xtcc -c /ram/bad.o bad.c",
             "bad.c:1: error: floating point is unsupported on compact i386\r\nExit 1"),
            ("ls /ram/bad.o", "Not found"),
            ("rm bad.c", "OK"),
        ])
    boot(IMAGE.read_bytes(), tuple(cases), packets, gs_tls=True, timeout_us=60_000_000)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tools", type=Path, default=ROOT / "build/tinycc")
    args = parser.parse_args()
    run(args.tools)
    print("XILIANOS COMPACT TINYCC PASS")
