# SPDX-License-Identifier: GPL-3.0-only
"""Check the no-video devfs listing and repeated Linux i386 I/O in Unicorn."""
import argparse
import hashlib
from pathlib import Path

from boot_i386 import IMAGE, boot
from uart_elf import cases, packets, transfer

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("kernel", type=Path, nargs="?", default=IMAGE)
parser.add_argument("elf", type=Path, nargs="?", default=IMAGE.with_name("DEVICES.ELF"))
args = parser.parse_args()
probe = args.elf.read_bytes()
print("DEVICES.ELF SHA256", hashlib.sha256(probe).hexdigest())
cases.extend([("ls /dev", "<CHR> null\r\n<CHR> zero\r\n<CHR> full"),
              ("cat /dev/zero", "Access denied"), ("cat /dev/full", "Access denied"),
              ("cp /dev/zero /ram/never", "Access denied"), ("ls /ram", "(empty)")])
for _ in range(2):
    transfer(probe, "ELF OK\r\ni386 devices OK\r\nExit 0")
boot(args.kernel.read_bytes(), tuple(cases), packets)
print("XILIANOS LINUX DEVICES I386 PASS")
