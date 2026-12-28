# SPDX-License-Identifier: GPL-3.0-only
"""Run the unmodified Linux dirfd probe twice, then check shell state."""
import argparse
import hashlib
from pathlib import Path

from boot_i386 import IMAGE, boot
from uart_elf import cases, packets, transfer

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("kernel", type=Path, nargs="?", default=IMAGE)
parser.add_argument("elf", type=Path, nargs="?", default=IMAGE.with_name("DIRFD.ELF"))
parser.add_argument("--legacy", action="store_true", help="require ENOSYS on all five calls")
args = parser.parse_args()
probe = args.elf.read_bytes()
print("DIRFD.ELF SHA256", hashlib.sha256(probe).hexdigest())
cases.append(("cd /ram", "OK"))
cases.append(("mkdir /ram/sandbox", "OK"))
cases.append(("write /ram/untouched keep", "OK"))
result = "ENOSYS\r\nExit 77" if args.legacy else "OK\r\nExit 0"
for _ in range(2):
    transfer(probe, "ELF OK\r\ni386 dirfd " + result, " /ram/sandbox")
    cases.append(("ls /ram/sandbox", "(empty)"))
    cases.append(("pwd", "/ram"))
    cases.append(("cat /ram/untouched", "keep"))
boot(args.kernel.read_bytes(), tuple(cases), packets)
print("XILIANOS LINUX DIRFD LEGACY ENOSYS PASS" if args.legacy else
      "XILIANOS LINUX DIRFD I386 PASS")
