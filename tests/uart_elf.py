# SPDX-License-Identifier: GPL-3.0-only
"""Run actual UART ELF loader code. Build the HD kernel and LARGE.ELF first."""
from zlib import crc32

from boot_i386 import IMAGE, boot

cases, packets = [], {}


def transfer(data, result, args="", corrupt=False):
    check = crc32(data) ^ int(corrupt)
    packets[len(cases)] = f"{len(data):08X}{check:08X}" + data.hex().upper()
    flow = "NEXT\r\n" * ((len(data) + 511) // 512)
    cases.append(("linux :uart" + args, "XOS ELF1\r\n" + flow + result))


if __name__ == "__main__":
    abi = IMAGE.with_name("ABI.ELF").read_bytes()
    large = IMAGE.with_name("LARGE.ELF").read_bytes()
    if large.find(b"i386 high segment OK\n") <= 131072:
        raise AssertionError("LARGE.ELF must use data beyond the low staging area")
    cases.append(("write /ram/keep intact", "OK"))
    for header, error in [
        ("FFFFFFFF00000000", "Invalid ELF size"),
        ("0030000100000000", "Invalid ELF size"),
        ("0000003300000000", "Invalid ELF size"),
        ("000000G100000000", "ELF invalid hex"),
        ("0000003400000000" + "0" * 103 + "!", "NEXT\r\nELF invalid hex"),
    ]:
        packets[len(cases)] = header
        cases.append(("linux :uart", "XOS ELF1\r\n" + error))
    transfer(abi, "ELF CRC mismatch", corrupt=True)
    transfer(bytes(512), "ELF OK\r\nExpected a little-endian i386 ELF32 executable")
    transfer(abi, "ELF OK\r\ni386 stack envp auxv regs errno OK\r\nExit 37",
             ' alpha "two words"')
    transfer(abi, "ELF OK\r\nExit 11", " wrong")
    transfer(large, "ELF OK\r\ni386 high segment OK\r\nExit 0")
    cases.append(("cat /ram/keep", "intact"))
    boot(IMAGE.read_bytes(), tuple(cases), packets)
    print("XILIANOS UART ELF PASS")
