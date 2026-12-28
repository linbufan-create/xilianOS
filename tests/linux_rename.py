# SPDX-License-Identifier: GPL-3.0-only
"""Replay the freestanding Linux rename probe via the guest UART ELF loader."""
import argparse
import hashlib
from pathlib import Path

from boot_i386 import IMAGE, boot
from uart_elf import cases, packets, transfer

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("kernel", type=Path, nargs="?", default=IMAGE)
parser.add_argument("elf", type=Path, nargs="?", default=IMAGE.with_name("RENAME.ELF"))
args = parser.parse_args()
probe = args.elf.read_bytes()
print("RENAME.ELF SHA256", hashlib.sha256(probe).hexdigest())
# A second run must not encounter files or descriptors left by the first.
for _ in range(2):
    transfer(probe, "ELF OK\r\ni386 rename OK\r\nExit 0", " /ram")
    cases.append(("ls /ram", "(empty)"))
boot(args.kernel.read_bytes(), tuple(cases), packets)
print("XILIANOS LINUX RENAME I386 PASS")
