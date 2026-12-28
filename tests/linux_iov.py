# SPDX-License-Identifier: GPL-3.0-only
"""Build tests/linux_iov.c as build/IOV.ELF with build_app.ps1 -LinuxAbi."""
from hashlib import sha256

from boot_i386 import IMAGE, boot
from uart_elf import cases, packets, transfer

guest = IMAGE.with_name("IOV.ELF").read_bytes()
print("IOV.ELF SHA256", sha256(guest).hexdigest())
cases.extend([("mkdir /ram/iov", "OK"), ("write /ram/keep stable", "OK")])
for _ in range(2):
    transfer(guest, "ELF OK\r\ni386 IOV_MAX OK\r\nExit 0", " /ram/iov")
    cases.extend([("ls /ram/iov", "(empty)"), ("cat /ram/keep", "stable")])
cases.append(("rmdir /ram/iov", "OK"))
boot(IMAGE.read_bytes(), tuple(cases), packets)
print("XILIANOS I386 IOV_MAX PASS")
