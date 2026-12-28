# SPDX-License-Identifier: GPL-3.0-only
"""Replay the unchanged i386 positioned probe twice and check directory cleanup."""
import argparse
import hashlib
from pathlib import Path

from boot_i386 import IMAGE, boot
from uart_elf import cases, packets, transfer

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("kernel", type=Path, nargs="?", default=IMAGE)
parser.add_argument("elf", type=Path, nargs="?", default=IMAGE.with_name("POSITION.ELF"))
parser.add_argument("--legacy", action="store_true", help="require ENOSYS for both positioned I/O calls")
args = parser.parse_args()
probe = args.elf.read_bytes()
print("POSITION.ELF SHA256", hashlib.sha256(probe).hexdigest())
cases.extend([("cd /ram", "OK"), ("mkdir sandbox", "OK"), ("write item keep", "OK")])
result = "ENOSYS\r\nExit 77" if args.legacy else "OK\r\nExit 0"
for _ in range(2):
    transfer(probe, "ELF OK\r\ni386 positioned " + result, " /ram/sandbox")
    cases.extend([("pwd", "/ram"), ("ls sandbox", "(empty)"), ("cat item", "keep")])
cases.append(("rmdir sandbox", "OK"))
boot(args.kernel.read_bytes(), tuple(cases), packets)
print("XILIANOS LINUX POSITIONED LEGACY ENOSYS PASS" if args.legacy else
      "XILIANOS LINUX POSITIONED I386 PASS")
