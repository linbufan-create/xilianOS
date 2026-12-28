# SPDX-License-Identifier: GPL-3.0-only
"""Test the packaged i386 xdump on the synthetic FAT32 disk, with no board.
Build tests/board.ps1 -BuildOnly -Idt and build/makepkg_xdump.elf first.
"""
from hashlib import sha256

from boot_i386 import IMAGE, boot
from uart_elf import cases, packets, transfer

image = IMAGE.with_name("fixture.bin").read_bytes()
guest = IMAGE.with_name("makepkg_xdump.elf").read_bytes()
print("fixture.bin SHA256", sha256(image).hexdigest())
print("makepkg_xdump.elf SHA256", sha256(guest).hexdigest())

# MESSAGE.TXT spans FAT clusters 3 and 9. The last CR in cluster 3 and the
# first LF in cluster 9 must remain separate bytes, and ESC must print as '.'.
transfer(guest, "ELF OK\r\n"
         "000001fc  41 41 41 0d 0a 78 6f 73  3e 20 1b 68 65 6c 6c 6f  |AAA..xos> .hello|\r\n"
         "0000020c\r\nExit 0", " -s508 -n16 /sd/message.txt")
# A bounded read across the same boundary must stop early, before EOF.
transfer(guest, "ELF OK\r\n000001fe  41 0d  0a 78  |A..x|\r\n00000202\r\nExit 0",
         " -s510 -n4 -w4 /sd/MESSAGE.TXT")
transfer(guest, "ELF OK\r\n00000000\r\nExit 0", " /sd/empty.txt")
cases.append(("cat /sd/message.txt", "A" * 511 + "\r\nxos> ?hello"))
boot(image, tuple(cases), packets)
print("XILIANOS I386 XDUMP FRAGMENTED FAT32 PASS")
