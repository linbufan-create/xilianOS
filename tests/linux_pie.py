# SPDX-License-Identifier: GPL-3.0-only
"""Repeat a real i386 static PIE to test biased auxv, data and BSS via UART."""
import argparse
import hashlib
from struct import pack
from pathlib import Path

from boot_i386 import IMAGE, boot
from uart_elf import cases, packets, transfer

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("kernel", type=Path, nargs="?", default=IMAGE)
parser.add_argument("elf", type=Path, nargs="?", default=IMAGE.with_name("PIE.ELF"))
parser.add_argument("--relative", action="store_true", help="test guest-applied R_386_RELATIVE")
parser.add_argument("--legacy", action="store_true", help="expect rejection of the relative table")
args = parser.parse_args()
if args.legacy and not args.relative:
    parser.error("--legacy requires --relative")
probe = args.elf.read_bytes()
if probe[16:20] != b"\x03\x00\x03\x00":
    raise AssertionError("Expected an i386 ET_DYN executable")
print("PIE.ELF SHA256", hashlib.sha256(probe).hexdigest())
for _ in range(2):
    transfer(probe, "ELF OK\r\ni386 PIE OK\r\nExit 0")
if args.relative:
    rel = IMAGE.with_name("REL.ELF").read_bytes()
    print("REL.ELF SHA256", hashlib.sha256(rel).hexdigest())
    # A real LLD-linked program with a sentinel, a data pointer and two
    # function pointers. Reject a bad entry size before entering the guest.
    entry = pack("<II", 19, 8)
    if rel.count(entry) != 1 or rel.count(pack("<II", 18, 32)) != 1:
        raise AssertionError("Expected four Elf32_Rel records")
    error = "ELF OK\r\nInvalid or unsupported PIE dynamic table"
    transfer(rel.replace(entry, pack("<II", 19, 12)), error)
    for _ in range(2):
        transfer(rel, error if args.legacy else "ELF OK\r\ni386 relative PIE OK\r\nExit 0")
boot(args.kernel.read_bytes(), tuple(cases), packets)
print("XILIANOS LINUX PIE I386 PASS")
