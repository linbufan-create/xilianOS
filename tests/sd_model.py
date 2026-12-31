# SPDX-License-Identifier: GPL-3.0-only
"""In-memory SDHC fixture for the Tang kernel's byte-wide command engine.

Guest sd.h and sd_write.h still perform SPI commands and CRC checks. Both
FAT copies, the MBR and all payloads live exclusively in this process.
No host drives or card readers are opened. Timing and power loss are not modeled.
"""
import argparse
from binascii import crc_hqx
from collections import deque
from pathlib import Path
from struct import pack_into, unpack_from

from boot_i386 import IMAGE, boot

BASE, SPAN, FAT_SIZE = 2048, 70000, 550
FAT = BASE + 32
ROOT = FAT + FAT_SIZE * 2
ZERO = bytes(512)


class SDCard:
    """Keep the same instance across boots. Each sector is 512 bytes."""

    def __init__(self):
        self.reads, self.writes = [], []
        self.bad_read_lba = self.fail_write = None
        self.sectors = {}
        self.address = bytearray(4)
        self.response = deque()
        self.byte = 255
        self.armed = self.app_cmd = self.ready = False
        self.block = None

        # Same two-FAT, one-sector-cluster layout as tests/publish.c.
        mbr = self.sectors[0] = bytearray(512)
        mbr[510:] = b"\x55\xaa"
        mbr[450] = 12
        pack_into("<II", mbr, 454, BASE, SPAN)
        bpb = self.sectors[BASE] = bytearray(512)
        bpb[:3] = b"\xeb\x58\x90"
        pack_into("<HBHB", bpb, 11, 512, 1, 32, 2)
        pack_into("<III", bpb, 28, BASE, SPAN, FAT_SIZE)
        pack_into("<IH", bpb, 44, 2, 1)
        bpb[82:90] = b"FAT32   "
        bpb[510:] = b"\x55\xaa"
        info = self.sectors[BASE + 1] = bytearray(512)
        pack_into("<I", info, 0, 0x41615252)
        pack_into("<III", info, 484, 0x61417272, 0xffffffff, 0xffffffff)
        pack_into("<I", info, 508, 0xaa550000)
        for lba in (FAT, FAT + FAT_SIZE):
            table = self.sectors[lba] = bytearray(512)
            pack_into("<III", table, 0, 0x0ffffff8, 0x0fffffff, 0x0fffffff)
        self.sectors[ROOT] = bytearray(512)

    def _locate(self, name):
        # Inspect newly published root files independently of guest FatFs.
        stem, _, ext = name.upper().partition(".")
        key = (stem.ljust(8) + ext.ljust(3)).encode("ascii")
        directory = self.sectors[ROOT]
        for pos in range(0, 512, 32):
            if directory[pos:pos+11] != key:
                continue
            cluster = (unpack_from("<H", directory, pos+20)[0] << 16 |
                       unpack_from("<H", directory, pos+26)[0])
            size = unpack_from("<I", directory, pos+28)[0]
            sectors = []
            for _ in range((size + 511) // 512):
                lba = ROOT + cluster - 2
                assert ROOT < lba < BASE + SPAN and lba not in sectors
                sectors.append(lba)
                fat = FAT + cluster // 128
                assert self.sectors[fat] == self.sectors[fat + FAT_SIZE]
                cluster = unpack_from("<I", self.sectors[fat], cluster % 128 * 4)[0] & 0xfffffff
            assert cluster >= 0xffffff8
            return size, sectors
        raise FileNotFoundError(name)

    def file(self, name):
        size, sectors = self._locate(name)
        return b"".join(self.sectors[lba] for lba in sectors)[:size]

    def corrupt(self, name, offset=0):
        size, sectors = self._locate(name)
        if not 0 <= offset < size:
            raise IndexError(offset)
        self.sectors[sectors[offset // 512]][offset % 512] ^= 1

    def _data(self, data, bad=False):
        crc = crc_hqx(data, 0) ^ int(bad)
        self.response.extend([0, 0xfe])
        self.response.extend(data)
        self.response.extend(crc.to_bytes(2, "big"))

    def _command(self, cmd):
        if cmd == 255:
            self.response.clear()
            self.armed = False
            self.block = None
            return
        assert not self.response
        app, self.app_cmd = self.app_cmd, cmd == 55
        if cmd == 0:
            self.ready = False
            self.response.append(1)
        elif cmd == 8:
            self.response.extend([1, 0, 0, 1, 0xaa])
        elif cmd == 55:
            self.response.append(int(not self.ready))
        elif cmd == 41 and app:
            self.ready = True
            self.response.append(0)
        elif not self.ready:
            raise AssertionError(f"CMD{cmd} before ACMD41")
        elif cmd == 58:
            self.response.extend([0, 0xc0, 0xff, 0x80, 0])
        elif cmd == 9:
            csd = bytearray(16)
            csd[0], csd[9] = 0x40, 127
            self._data(csd)
        elif cmd == 13:
            self.response.extend([0, 0])
        elif cmd == 17:
            lba = int.from_bytes(self.address, "little")
            assert lba == 0 or BASE <= lba < BASE + SPAN
            self.reads.append(lba)
            self._data(self.sectors.get(lba, ZERO), lba == self.bad_read_lba)
        elif cmd == 24:
            assert self.armed
            self.armed = False
            self.dest = int.from_bytes(self.address, "little")
            assert BASE < self.dest < BASE + SPAN
            self.response.extend([0, 255])
            self.block = bytearray()
        else:
            raise AssertionError(f"Unexpected SD CMD{cmd}")

    def read(self, port):
        if port == 0x90:
            return 0xa4  # always idle
        if port == 0x91:
            return self.byte
        if port == 0x97:
            return 0xc7
        raise AssertionError(f"Unexpected SD IN {port:#x}")

    def write(self, port, value):
        if port == 0x90:
            self._command(value)
        elif port == 0x91:
            assert value == 255
            self.byte = self.response.popleft() if self.response else 255
        elif 0x92 <= port <= 0x95:
            self.address[port - 0x92] = value
        elif port == 0x97:
            assert value == 0xa5
            self.armed = True
        elif port == 0x96:
            assert self.block is not None and not self.response
            self.block.append(value)
            if len(self.block) == 515:
                data = self.block[1:513]
                assert self.block[0] == 0xfe
                assert crc_hqx(data, 0) == int.from_bytes(self.block[513:], "big")
                self.block = None
                self.writes.append(self.dest)
                if len(self.writes) == self.fail_write:
                    self.response.extend([0x0d, 255])
                else:
                    self.sectors[self.dest] = data
                    self.response.extend([0x05, 0, 255])
        else:
            raise AssertionError(f"Unexpected SD OUT {port:#x}")


def smoke(image):
    card = SDCard()
    boot(image, (("write /ram/test hello", "OK"), ("save /ram/test TEST.BIN", "OK")), sd=card)
    assert card.writes == [ROOT + 1, FAT + FAT_SIZE, FAT, ROOT]
    assert card.file("TEST.BIN") == b"hello"
    writes = card.writes.copy()
    boot(image, (("cat /sd/TEST.BIN", "hello"), ("write /ram/test other", "OK"),
                 ("save /ram/test TEST.BIN", "Already exists")), sd=card)
    assert card.writes == writes and card.file("TEST.BIN") == b"hello"
    card.corrupt("TEST.BIN")
    assert card.file("TEST.BIN") == b"iello"
    boot(image, (("cat /sd/TEST.BIN", "iello"),), sd=card)
    assert card.writes == writes
    card.bad_read_lba = ROOT + 1
    boot(image, (("cat /sd/TEST.BIN", "Filesystem read failed"),), sd=card)
    assert card.writes == writes
    failed = SDCard()
    failed.fail_write = 1
    message = "SD commit uncertain. Check card before retry"
    boot(image, (("write /ram/test hello", "OK"), ("save /ram/test TEST.BIN", message),
                 ("save /ram/test MORE.BIN", message)), sd=failed)
    assert failed.writes == [ROOT + 1] and failed.sectors[ROOT] == ZERO
    print("XILIANOS I386 SD MODEL PASS")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("kernel", nargs="?", type=Path, default=IMAGE)
    smoke(parser.parse_args().kernel.read_bytes())
