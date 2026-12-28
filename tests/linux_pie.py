# SPDX-License-Identifier: GPL-3.0-only
"""Repeat a real i386 static PIE to test biased auxv, data and BSS via UART."""
import argparse
import hashlib
from pathlib import Path

from boot_i386 import IMAGE, boot
from uart_elf import cases, packets, transfer

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("kernel", type=Path, nargs="?", default=IMAGE)
parser.add_argument("elf", type=Path, nargs="?", default=IMAGE.with_name("PIE.ELF"))
args = parser.parse_args()
probe = args.elf.read_bytes()
if probe[16:20] != b"\x03\x00\x03\x00":
    raise AssertionError("Expected an i386 ET_DYN executable")
print("PIE.ELF SHA256", hashlib.sha256(probe).hexdigest())
for _ in range(2):
    transfer(probe, "ELF OK\r\ni386 PIE OK\r\nExit 0")
boot(args.kernel.read_bytes(), tuple(cases), packets)
print("XILIANOS LINUX PIE I386 PASS")
