# SPDX-License-Identifier: GPL-3.0-only
"""Persist a native xaur installation through fresh full-kernel boots on a simulated SDHC."""
import argparse
from copy import deepcopy
from pathlib import Path
from struct import Struct, pack_into, unpack_from
from zlib import crc32

from aur_sync_i386 import BUILD, setup, success
from boot_i386 import IMAGE, boot
from sd_model import SDCard, ROOT
from uart_elf import cases, packets, transfer

SLOT = "XAUR0001.ENV"
RESTORED = "Loaded /sd/" + SLOT
ENTRY = Struct("<IHBB64s")
CHECK = [
    ("pacman -Qkk pacman", "pacman: 2 total files, 0 altered files\r\nExit 0"),
    ("pacman -Qkk rot13", "rot13: 1 total file, 0 altered files\r\nExit 0"),
    ("linux /ram/bin/rot13 XilianOS", "KvyvnaBF \r\nExit 0"),
]
REBUILD = [
    ("pacman -R --noconfirm rot13", "removed rot13 3-3\r\nExit 0"),
    success("rot13", "3-3"), CHECK[2],
]


def run(image, card, commands, *, banner="", radio=None):
    cases.clear()
    packets.clear()
    for cmd, reply in commands:
        if isinstance(cmd, Path):
            transfer(cmd.read_bytes(), "ELF OK\r\n" + reply + "\r\nExit 0")
        else:
            cases.append((cmd, reply))
    boot(image, tuple(cases), packets, gs_tls=True, sd=card, com2=radio,
         boot_output=banner.encode("ascii"), timeout_us=120_000_000)


def records(blob):
    magic, crc, size, count = unpack_from("<4sIII", blob)
    assert magic == b"XEV1" and size == len(blob) <= 0xa2000
    assert crc == crc32(blob[8:]) and 0 < count < 64
    cursor = 16 + count * ENTRY.size
    paths = [""]
    entries = {}
    for i in range(count):
        n, mode, parent, kind, raw = ENTRY.unpack_from(blob, 16 + i * ENTRY.size)
        name = raw.rstrip(b"\0").decode("ascii")
        assert 1 <= len(name) <= 63 and "\0" not in name and "/" not in name
        path = paths[parent] + "/" + name
        assert path not in entries and mode <= 0o777 and kind in (4, 8)
        assert not n or kind == 8
        entries[path] = (mode, blob[cursor:cursor + n])
        paths.append(path)
        cursor += n
    assert cursor == size
    return entries


def initial(image, card, client, radio=None):
    steps = [
        ("xenv", "xenv save NNNN | xenv load NNNN"),
        ("xenv save 123", "xenv save NNNN | xenv load NNNN"),
        ("xenv save 0001x", "xenv save NNNN | xenv load NNNN"),
        ("xenv load 00/1", "xenv save NNNN | xenv load NNNN"),
        ("xenv save 0001", "Incomplete environment"),
        ("write /ram/private do-not-export", "OK"),
    ]
    steps.extend(setup(BUILD / "tinycc/stage.elf", client))
    steps.extend([
        ("xpm -S uname", "Installed /ram/bin/uname"),
        success("rot13", "3-3", cached=["rot13"] if radio else []),
        ("write /ram/db/db.lck busy", "OK"),
        ("xenv save 0001", "Incomplete environment"),
        ("rm /ram/db/db.lck", "OK"),
        ("xenv save 0001", "Saved /sd/" + SLOT),
        ("xenv save 0001", "Slot occupied"),
        ("xenv load 0001", "RAM target occupied"),
        ("cat /ram/private", "do-not-export"),
        CHECK[2],
    ])
    run(image, card, steps, radio=radio)
    assert card.writes[-1] == ROOT and card.writes.count(ROOT) == 1
    blob = card.file(SLOT)
    files = records(blob)
    assert files["/xtcc"] == (0o755, (BUILD / "tinycc/xtcc.elf").read_bytes())
    assert files["/xlib.o"] == (0o644, (BUILD / "tinycc/xlib.o").read_bytes())
    assert files["/bin/pacman"] == (0o755, (BUILD / "pacman.elf").read_bytes())
    assert files["/xaur"][0] == files["/bin/rot13"][0] == 0o755
    assert files["/aur/rot13/src.tar.gz"][1][:2] == b"\x1f\x8b"
    assert b"do-not-export" not in blob and "/bin/uname" not in files
    print("Snapshot", len(blob), "bytes", len(files), "entries", len(card.writes), "writes", flush=True)
    return blob


def second_save(image, card, blob):
    # Fork the same card before removing rot13 and saving a new snapshot.
    failed = deepcopy(card)
    old_root = bytes(card.sectors[ROOT])
    steps = [("xenv load 0001", RESTORED), REBUILD[0]]
    run(image, card, steps + [("xenv save 0002", "Saved /sd/XAUR0002.ENV")])
    assert card.file(SLOT) == blob
    assert "/bin/rot13" not in records(card.file("XAUR0002.ENV"))
    writes = card.writes[len(failed.writes):]
    assert writes[-1] == ROOT and writes.count(ROOT) == 1

    # Reject exactly the final CMD24. The SD model counts rejected writes.
    failed.fail_write = len(card.writes)
    uncertain = "SD commit uncertain. Check card before retry"
    run(image, failed, steps + [
        ("xenv save 0002", uncertain),
        ("xenv save 0003", uncertain),
        ("write /ram/test ok", "OK"),
        ("save /ram/test TEST.BIN", uncertain),
    ])
    assert failed.writes == card.writes
    # Both FAT copies may already allocate the new chain. Only the root
    # should differ from the successful save, leaving slot 0001 visible.
    assert failed.sectors == {**card.sectors, ROOT: old_root}
    assert failed.file(SLOT) == blob
    run(image, failed, [("xenv load 0002", "Not found"),
                        ("xenv load 0001", RESTORED), *CHECK])
    assert failed.writes == card.writes
    print("ok rejected directory write: both publishers blocked, prior slot restored")


def reboot(image, card, blob, auto):
    writes = list(card.writes)
    run(image, card, [
        ("write /ram/private after-reboot", "OK"),
        ("xenv load 0001", RESTORED),
        ("cat /ram/private", "after-reboot"),
        ("ls /ram/bin/uname", "Not found"),
        *CHECK, *REBUILD,
    ])
    assert card.writes == writes
    if auto:
        # No UART uploads or radio available to any new boot.
        run(auto, card, CHECK + REBUILD, banner=RESTORED + "\r\n")
        run(auto, SDCard(), [("ls /ram/xtcc", "Not found")], banner="Not found\r\n")
        assert card.writes == writes
    run(image, card, [("write /ram/pm.conf keep", "OK"),
                      ("xenv load 0001", "RAM target occupied"),
                      ("cat /ram/pm.conf", "keep"), ("ls /ram/xaur", "Not found")])
    # Exhaust the node budget without touching the environment's root names.
    run(image, card, [(f"write /ram/t{i} ok", "OK") for i in range(50)] + [
        ("xenv load 0001", "No space left"), ("ls /ram/xtcc", "Not found"),
        ("cat /ram/t49", "ok")])
    assert card.writes == writes and card.file(SLOT) == blob
    card.corrupt(SLOT, len(blob)-1)
    empty = [("ls /ram/bin", "Not found"), ("ls /ram/xtcc", "Not found")]
    run(image, card, [("xenv load 0001", "Invalid environment")] + empty)
    if auto:
        run(auto, card, empty, banner="Invalid environment\r\n")
    card.corrupt(SLOT, len(blob)-1)
    assert card.file(SLOT) == blob and card.writes == writes

    # Generate well-checksummed but invalid first records on the synthetic card.
    _, sectors = card._locate(SLOT)
    for offset, value in [(6, b"\x01"), (7, b"\x02"), (8, b"../\0"), (4, b"\xff\xff")]:
        malformed = bytearray(blob)
        malformed[16+offset:16+offset+len(value)] = value
        pack_into("<I", malformed, 4, crc32(malformed[8:]))
        card.sectors[sectors[0]][:] = malformed[:512]
        run(image, card, [("xenv load 0001", "Invalid environment")] + empty)
    card.sectors[sectors[0]][:] = blob[:512]
    assert card.writes == writes
    second_save(image, card, blob)
    fallback = [("xenv load 0002", "Loaded /sd/XAUR0002.ENV"),
                ("ls /ram/bin/rot13", "Not found"), success("rot13", "3-3"), CHECK[2]]
    writes = list(card.writes)
    run(image, card, fallback)
    if auto:
        # A damaged boot slot must leave a usable prompt and no partial tree.
        card.corrupt(SLOT, len(blob)-1)
        run(auto, card, fallback, banner="Invalid environment\r\n")
        card.corrupt(SLOT, len(blob)-1)
    assert card.file(SLOT) == blob and card.writes == writes


def rtl(auto, card):
    from aur_tinycc import replay

    class Trace:
        def __init__(self):
            self.data = bytearray()

        def read(self, port):
            value = card.read(port)
            self.data.extend((port - 0x90, value))
            return value

        def write(self, port, value):
            self.data.extend((port - 0x90 + 8, value))
            card.write(port, value)

    stream = Trace()
    banner = (RESTORED + "\r\n").encode("ascii")
    commands = CHECK + REBUILD
    writes = list(card.writes)
    run(auto.read_bytes(), stream, commands, banner=banner.decode("ascii"))
    assert card.writes == writes and stream.data
    print("Replaying", len(stream.data) // 2, "SD port operations", flush=True)
    replay(commands, auto, sd_trace=stream.data, boot_output=banner)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--kernel", type=Path, default=IMAGE, help="full Tang kernel without auto-restore")
    parser.add_argument("--auto", type=Path, help="kernel built with -RestoreEnv 0001")
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--client", type=Path, help="offline rot13 3-3 stage.elf")
    source.add_argument("--network", type=Path, help="--sync rot13 client directory for 192.168.1.8:8080")
    parser.add_argument("--rtl", action="store_true", help="replay auto-restore and rebuild on compact RTL")
    args = parser.parse_args()
    if args.rtl and not args.auto:
        parser.error("--rtl requires --auto")
    image = args.kernel.read_bytes()
    card = SDCard()
    if args.network:
        from aur_network_i386 import TCP, serving
        with serving([args.network / "pins/rot13"]) as address:
            radio = TCP(address, ["rot13"])
            blob = initial(image, card, args.network / "stage.elf", radio)
            assert radio.requests == ["rot13"] and radio.closes == 1
    else:
        blob = initial(image, card, args.client)
    reboot(image, card, blob, args.auto.read_bytes() if args.auto else None)
    if args.rtl:
        rtl(args.auto, card)
    print("XILIANOS SD ENVIRONMENT PASS")


if __name__ == "__main__":
    main()
