# SPDX-License-Identifier: GPL-3.0-only
"""Execute the HD boot stage, handoff and full kernel on modeled NOR and SD.

Use scripts/build_hd.ps1 without startup environment restoration. Build with
-KeepAppSymbols and test with --require-large to exercise the warm reload.
No media or serial devices are opened. The port models have no physical timing.
"""
import argparse
from collections import deque
from pathlib import Path
from struct import pack, pack_into, unpack_from
from zlib import crc32

from boot_i386 import ENTRY, IMAGE, PROMPT, RAM_END, boot, uc, x86
from desktop_i386 import Wide
from sd_model import FAT, FAT_SIZE, ROOT, SDCard

SLOT = 128 * 1024
MAX_KERNEL = 192 * 1024
HANDOFF = 0x80000
BOOT_BANNER = b"XOS SPI PAIR [A] recovery [B] desktop [S] SD [U] UART default C\r\n"
WELCOME = b"XilianOS 0.3-dev\r\nType help for commands.\r\n"
SD_ATTEMPT = b"Trying XOSHD.BIN\r\nXOS SD BOOT\r\n"
SD_RETRY = SD_ATTEMPT + b"Bad XOS1 image\r\nXOS SD BOOT\r\n"


def check_guests(build, image, slot):
    # A UART rebuild can replace the flat kernel alone. A later -Pack run
    # can also replace XOSBOOT.BIN without refreshing the HD artifacts.
    if (build / "XilianOS.bin").read_bytes() != image[16:]:
        raise ValueError("XilianOS.bin differs from the XOSHD.BIN payload")
    if (build / "XOSBOOT.BIN").read_bytes() != image:
        raise ValueError("local XOSBOOT.BIN differs from XOSHD.BIN")
    # A failed rebuild can leave a valid old installer next to a new slot.
    # Check the embedded payload and distinguish the read-only probe from
    # the writer even when both were built for exactly the same image.
    for name, payload, marker in (
        ("spi_hd_slot.bin", slot, b"HD C MATCH 131072\r\n"),
        ("install_hd.bin", slot, b"HD INSTALL MATCH 131072\r\n"),
        ("provision_hd.bin", image, b"XOSHD.BIN VERIFIED\r\n"),
    ):
        guest = (build / name).read_bytes()
        before, found, after = guest.partition(payload)
        if not found:
            raise ValueError(f"{name}: embedded image differs from this HD build")
        if marker not in before and marker not in after:
            raise ValueError(f"{name}: missing expected guest marker")
    print("ok HD kernel, local SD images, probe, Flash installer and SD provisioner payloads")


def boot_card(files):
    card = SDCard()
    root = card.sectors[ROOT]
    cluster = 3
    for index, (name, image) in enumerate(files.items()):
        pos = 32 * index
        stem, ext = name.split(".")
        root[pos:pos+11] = (stem.ljust(8) + ext).encode("ascii")
        root[pos + 11] = 0x20
        pack_into("<HI", root, pos + 26, cluster, len(image))
        for offset in range(0, len(image), 512):
            link = cluster + 1 if offset + 512 < len(image) else 0x0fffffff
            for base in (FAT, FAT + FAT_SIZE):
                sector = card.sectors.setdefault(base + cluster // 128, bytearray(512))
                pack_into("<I", sector, cluster % 128 * 4, link)
            card.sectors[ROOT + cluster - 2] = bytearray(image[offset:offset + 512].ljust(512, b"\0"))
            cluster += 1
        assert card.file(name) == image
    return card


def check_desktop(image):
    # The legacy C2 wallpaper shares the idle application arena with warm
    # boot. Poison the cache with a rejected image, then compare full frames.
    class C2(Wide):
        def __init__(self):
            super().__init__()
            self.rgb = bytearray()
            self.graphics = False

        def read(self, port):
            if port == 0x3dc:
                return 0
            if port == 0x3d0:
                return 0xb0 | (2 if len(self.rgb) >= 19200 else 0) | self.graphics
            return super().read(port)

        def write(self, port, value):
            if port == 0x3d1:
                self.rgb.append(value)
            elif port == 0x3d0 and value in (0, 1, 2):
                self.graphics = value == 1
            elif port not in (0x3d6, 0x3d7):
                super().write(port, value)

    video = C2()
    card = boot_card({"XOSBOOT.BIN": image})
    card.corrupt("XOSBOOT.BIN", len(image) - 1)
    gui = ("gui", "UI GUI Home Files")
    boot(image[16:], (gui, ("sdboot", "XOS SD BOOT\r\nBad XOS1 image"), gui),
         video=video, sd=card, timeout_us=60_000_000)
    assert not card.writes and len(video.rgb) == 38400
    assert video.rgb[:19200] == video.rgb[19200:]
    print("ok C2: wallpaper redrawn after failed sdboot")


def recovery_image(marker, size):
    # Stop immediately at the recovered entry. Distinct lengths and bytes
    # distinguish the two payloads even if the selector prints the wrong name.
    payload = b"\xf4" + marker * (size - 1)
    return pack("<4sIII", b"XOS1", ENTRY, size, crc32(payload)) + payload


def exercise(stage, slot, image, source, trace=None):
    pair = b"\xff" * (2 * SLOT)
    expected = image
    all_bad = source == "auto-all-bad"
    partial = source == "partial-B"
    retry_a = source == "retry-A"
    nor_fallback = retry_a or source in ("fallback-A", "fallback-B")
    bad_inner_crc = nor_fallback or all_bad
    bad_choice = source in ("bad-A", "bad-B")
    forced = bad_choice or source in ("force-A", "force-B")
    busy = {"wait-C": 1023, "timeout-B": 1024}.get(source, 0)
    pair_boot = nor_fallback or partial or forced or source == "timeout-B"
    # Use identical valid slots on both sides of the busy timeout.
    if pair_boot or busy or all_bad:
        a = recovery_image(b"A", SLOT - 16)
        b = recovery_image(b"B", 513)
        if pair_boot:
            expected = a if source.endswith("-A") else b
        if source == "bad-A" or all_bad:
            a = a[:-1] + bytes([a[-1] ^ 1])
        if retry_a or source in ("fallback-A", "bad-B") or all_bad:
            b = b[:-1] + bytes([b[-1] ^ 1])
        pair = a + b.ljust(SLOT, b"\xff")
    if source == "fallback":
        # Blank A/B and a damaged C should fall through to the SD image.
        slot = slot[:-1] + bytes([slot[-1] ^ 1])
    elif partial:
        # Only the first 256-byte installer page reached the erased slot.
        # Keep the original header, including its length and checksum.
        assert len(slot) > 256
        slot = slot[:256].ljust(len(slot), b"\xff")
        assert crc32(slot[16:]) != unpack_from("<I", slot, 12)[0]
    elif bad_inner_crc:
        # Flip the final literal, keeping XLC1's outer checksum valid.
        # The stage must finish decoding before detecting the inner CRC error.
        slot = bytearray(slot)
        slot[-1] ^= 1
        if slot[:4] == b"XLC1":
            pack_into("<I", slot, 12, crc32(slot[16:]))
    # Only the capacity byte differs. Keep C valid and send no override key.
    wrong_capacity = source == "wrong-capacity"
    jedec = b"\x0b\x40\x16" if wrong_capacity else b"\x0b\x40\x17"
    streams = (b"", jedec, pair, slot.ljust(SLOT, b"\xff"))
    stream = deque()
    commands = []
    id_reads = []
    polls, pair_reads = [], []
    last_status, c_reads = bytearray(), []
    sd_failed = source == "sd-both-bad" or all_bad
    limit_sd = source == "sd-size-limit"
    sd_probe = source == "sd-short-recovery" or limit_sd
    dual = source == "sd-retry" or sd_probe or sd_failed
    key = source
    if bad_inner_crc or partial or source == "timeout-B":
        key = "fallback"
    elif dual or source == "legacy":
        key = "S"
    elif source == "wait-C":
        key = "C"
    elif forced:
        key = source[-1]
    rx = deque(key.encode("ascii") if key in ("S", "U") else b"")
    tx = bytearray()
    if source == "legacy":
        card = boot_card({"XOSBOOT.BIN": image})
    elif limit_sd:
        # Both files have valid lengths and CRCs internally. Only the FAT
        # byte count can reject the first one before any payload read.
        oversized = recovery_image(b"H", MAX_KERNEL + 1)
        expected = recovery_image(b"R", MAX_KERNEL)
        card = boot_card({"XOSHD.BIN": oversized, "XOSBOOT.BIN": expected})
        untouched = b"\xa5" * len(oversized)
    elif dual:
        # A late payload error must not prevent trying the second file.
        if source == "sd-short-recovery":
            expected = recovery_image(b"R", 513)
        card = boot_card({"XOSHD.BIN": image, "XOSBOOT.BIN": expected})
        card.corrupt("XOSHD.BIN", len(image) - 1)
        if sd_failed:
            card.corrupt("XOSBOOT.BIN", len(image) - 2)
    else:
        card = boot_card({"XOSHD.BIN": image})
    video = Wide()

    def read_port(cpu, port, size, _):
        assert size == 1
        if port in (0x9c, 0x9d):
            if retry_a and commands == [1, 2] and len(pair) - len(stream) == SLOT - 1:
                # Time out the last byte of the first A read only.
                assert port == 0x9c and len(last_status) < 1024
                value = 0xa2
                last_status.append(value)
            elif busy and commands == [1, 2, 3] and SLOT - len(stream) == len(slot) - 1:
                # Delay the last stored byte of C, before any erased padding.
                if port == 0x9c:
                    value = 0xa2 if len(last_status) < busy else 0xa3
                    last_status.append(value)
                else:
                    assert source == "wait-C" and last_status[-1:] == b"\xa3"
                    value = stream.popleft()
                    assert value == slot[-1]
            else:
                value = (0xa3 if stream else 0xa0) if port == 0x9c else stream.popleft()
            if trace is not None:
                trace.extend((port - 0x9c, value))
            return value
        if forced and port == 0x3fd and commands == [1, 2] and stream:
            # The final 512-byte poll is the last chance to override C.
            polls.append(len(pair) - len(stream))
            if polls[-1] == SLOT:
                rx.append(ord(key))
        if port == 0x3f8:
            if forced:
                assert commands == [1, 2] and len(pair) - len(stream) == SLOT
            return rx.popleft()
        if 0x90 <= port <= 0x97:
            return card.read(port)
        if 0x3d0 <= port <= 0x3df:
            return video.read(port)
        return {0x3fd: 0x20 | bool(rx), 0x99: 0x80, 0x9a: 1, 0xb0: 255}[port]

    def write_port(cpu, port, size, value, _):
        assert size == 1
        if port == 0x9c:
            if trace is not None:
                trace.extend((8, value))
            assert not stream or value == 0
            if commands == [1] and not value:
                # Measure consumption before the stop command discards the tail.
                id_reads.append(len(jedec) - len(stream))
            if commands[-1:] == [2] and not value:
                pair_reads.append(len(pair) - len(stream))
                if retry_a and commands == [1, 2, 3, 2]:
                    # Inspect the repaired backup before the handoff stub
                    # replaces it, while the rejected B is still in staging.
                    assert cpu.mem_read(HANDOFF, SLOT) == a
                    assert cpu.mem_read(0x40000, len(b)) == b
            if commands == [1, 2, 3] and not value:
                c_reads.append(SLOT - len(stream))
            stream.clear()
            if value:
                commands.append(value)
                if (bad_inner_crc or partial) and commands == [1, 2, 3, 2]:
                    # Check rejected C and saved A before advancing to B.
                    backup = a[:-1] + b"\xa5" if retry_a else pair[:SLOT]
                    assert cpu.mem_read(HANDOFF, SLOT) == backup
                    if bad_inner_crc:
                        damaged = image[:-1] + bytes([image[-1] ^ 1])
                        assert cpu.mem_read(0x40000, len(image)) == damaged
                    elif slot[:4] == b"XLC1":
                        # A bad outer CRC must stop before any LZ4 output.
                        assert cpu.mem_read(0xa0000, len(slot)) == slot
                        assert cpu.mem_read(0x40000, len(image)) == b"\xa5" * len(image)
                    else:
                        assert cpu.mem_read(0x40000, len(slot)) == slot
                stream.extend(streams[value])
        elif 0x90 <= port <= 0x95:
            if wrong_capacity:
                assert commands == [1] and id_reads == [3]
            if all_bad:
                # The last stop must precede even the first SD command.
                assert not stream and pair_reads == [SLOT, SLOT + len(b)]
                assert c_reads == [len(slot)]
            card.write(port, value)
        elif 0x3d0 <= port <= 0x3df:
            video.write(port, value)
        else:
            assert port == 0x3f8, f"Unexpected OUT {port:#x}"
            tx.append(value)
            if limit_sd and tx.endswith(b"Bad XOS1 image\r\n"):
                assert ROOT in card.reads and max(card.reads) == ROOT
                assert cpu.mem_read(0x40000, len(untouched)) == untouched
            if tx.endswith(b"No XOSBOOT.BIN\r\n" + PROMPT):
                # Restore the simulated card only after the failed attempt.
                card.corrupt("XOSHD.BIN", len(image) - 1)

    cpu = uc.Uc(uc.UC_ARCH_X86, uc.UC_MODE_32)
    cpu.mem_map(0, RAM_END)
    cpu.mem_write(ENTRY, b"\xa5" * len(image))
    cpu.mem_write(ENTRY, stage)
    if partial:
        cpu.mem_write(0x40000, b"\xa5" * len(image))
    if limit_sd:
        cpu.mem_write(0x40000, untouched)
    if retry_a:
        cpu.mem_write(HANDOFF + SLOT - 1, b"\xa5")
    cpu.reg_write(x86.UC_X86_REG_ESP, RAM_END)
    cpu.hook_add(uc.UC_HOOK_INSN, read_port, None, 1, 0, x86.UC_X86_INS_IN)
    cpu.hook_add(uc.UC_HOOK_INSN, write_port, None, 1, 0, x86.UC_X86_INS_OUT)

    # Stop at both real branch destinations, before the SDK can clear BSS.
    cpu.emu_start(ENTRY, HANDOFF, timeout=60_000_000)
    assert not rx and not stream and not card.writes
    expected_commands = {"C": [1, 2, 3], "S": [1, 2], "U": [1, 2], "A": [1, 2], "B": [1, 2],
                         "fallback": [1, 2, 3, 2], "wrong-capacity": [1]}
    assert id_reads == [3], (source, id_reads)
    assert commands == expected_commands[key], (source, commands)
    assert bool(card.reads) == (key == "S" or source == "fallback" or wrong_capacity or all_bad)
    if wrong_capacity:
        assert [lba for lba in card.reads if lba > ROOT] == card._locate("XOSHD.BIN")[1]
    if partial:
        assert c_reads == [len(slot)] and pair_reads == [SLOT, SLOT + len(expected)]
    if retry_a:
        assert last_status == b"\xa2" * 1024
        assert c_reads == [len(slot)] and pair_reads == [SLOT - 1, SLOT + len(b)]
    if busy:
        # nor_byte has 1024 polls per byte. The final poll can still succeed.
        if source == "wait-C":
            assert last_status == b"\xa2" * 1023 + b"\xa3"
            assert c_reads == [len(slot)]
        else:
            assert last_status == b"\xa2" * 1024
            assert c_reads == [len(slot) - 1]
    if forced:
        assert polls == list(range(512, SLOT + 1, 512)), (source, polls)
        assert pair_reads == [SLOT if key == "A" else SLOT + len(expected)], (source, pair_reads)
    if dual:
        # Metadata fits at or below ROOT in this single-cluster root fixture.
        primary = card._locate("XOSHD.BIN")[1]
        recovery = card._locate("XOSBOOT.BIN")[1]
        assert set(primary).isdisjoint(recovery)
        data_reads = [lba for lba in card.reads if lba > ROOT]
        if limit_sd:
            assert len(primary) == len(recovery) == 385
            assert data_reads == recovery
        else:
            assert data_reads == primary + recovery
        if source == "sd-short-recovery":
            assert len(recovery) == 2 and len(primary) > len(recovery)
    if bad_choice or source == "U" or sd_failed:
        pc = cpu.reg_read(x86.UC_X86_REG_EIP)
        assert not cpu.query(uc.UC_QUERY_TIMEOUT)
        assert ENTRY < pc < ENTRY + len(stage) and cpu.mem_read(pc - 1, 1) == b"\xf4", tx
        assert b"[U] UART" in tx and b"XilianOS" not in tx and b"CRC OK" not in tx, tx
        if sd_failed:
            assert tx == BOOT_BANNER + SD_RETRY + b"Bad XOS1 image\r\n", tx
        if all_bad:
            assert cpu.mem_read(HANDOFF, SLOT) == pair[:SLOT]
            assert cpu.mem_read(0x40000, len(image)) == card.file("XOSBOOT.BIN")
        if bad_choice:
            assert tx == BOOT_BANNER, tx
        print(f"ok {source}: stage halted for serial recovery without handoff")
        return
    assert cpu.reg_read(x86.UC_X86_REG_EIP) == HANDOFF, tx
    assert cpu.mem_read(0x40000, len(expected)) == expected
    path = b"SPI C " if key == "C" else SD_ATTEMPT
    if pair_boot:
        path = b"SPI " + source[-1].encode("ascii") + b" "
    elif source == "legacy":
        path += b"No XOSHD.BIN\r\nXOS SD BOOT\r\n"
    elif dual:
        path = SD_RETRY
    verified = b"XOS1 CRC OK bytes=%d\r\n" % (len(expected) - 16)
    prefix = bytes(tx)
    assert tx.endswith(path + verified), tx
    if partial:
        assert tx == BOOT_BANNER + b"SPI B " + verified, tx
    if retry_a:
        assert tx == BOOT_BANNER + b"SPI A " + verified, tx
    if sd_probe:
        assert tx == BOOT_BANNER + SD_RETRY + verified, tx
        # Check the staging tail, including the first byte beyond the limit.
        # Poison the destination only after the stage has exited.
        tail = (untouched if limit_sd else card.file("XOSHD.BIN"))[len(expected):]
        assert tail and cpu.mem_read(0x40000 + len(expected), len(tail)) == tail
        guard = bytes(byte ^ 0xff for byte in tail)
        guard_start = ENTRY + len(expected) - 16
        cpu.mem_write(ENTRY, b"\xa5" * (len(expected) - 16) + guard)

    def handoff():
        cpu.emu_start(HANDOFF, ENTRY, timeout=10_000_000)
        assert cpu.reg_read(x86.UC_X86_REG_EIP) == ENTRY
        assert cpu.reg_read(x86.UC_X86_REG_ESP) == RAM_END
        assert cpu.mem_read(ENTRY, len(expected) - 16) == expected[16:]

    expected_reads = list(card.reads) if sd_probe else []
    handoff()
    if sd_probe:
        assert cpu.mem_read(guard_start, len(guard)) == guard
    if pair_boot or sd_probe:
        cpu.emu_start(ENTRY, RAM_END, count=2)
        assert cpu.reg_read(x86.UC_X86_REG_EIP) == ENTRY + 1 and bytes(tx) == prefix
        assert card.reads == expected_reads and not card.writes
        print(f"ok {source}: recovery payload verified through entry HLT")
        return
    if source == "S" and len(image) > SLOT:
        # A cold stage at 0x40000 would spill past 0x60000 into live RAMFS.
        # The kernel must use its own staging space for a warm sdboot.
        cpu.mem_write(0x40000, bytes(16))
        card.corrupt("XOSHD.BIN", len(image) - 1)
        tx.clear()
        rx.extend(b"write /ram/private survived\rsdboot\rcat /ram/private\rsdboot\r")
        cpu.emu_start(ENTRY, HANDOFF, timeout=60_000_000)
        assert cpu.reg_read(x86.UC_X86_REG_EIP) == HANDOFF and not rx and not card.writes, tx
        assert tx.split(PROMPT) == [
            WELCOME, b"\r\nOK\r\n",
            b"\r\n" + SD_RETRY + b"No XOSBOOT.BIN\r\n",
            b"\r\nsurvived\r\n", b"\r\n" + SD_ATTEMPT + verified,
        ], tx
        assert cpu.mem_read(0x100000, len(image)) == image
        handoff()
        print("ok sdboot: RAMFS survived failed CRC, valid retry reached kernel entry")

    rx.extend(b"info\rhalt\r")
    tx.clear()
    cpu.emu_start(ENTRY, RAM_END, timeout=10_000_000)
    pc = cpu.reg_read(x86.UC_X86_REG_EIP)
    assert not rx and not cpu.query(uc.UC_QUERY_TIMEOUT) and cpu.mem_read(pc - 1, 1) == b"\xf4", tx
    assert tx.split(PROMPT) == [
        WELCOME,
        b"\r\nXilianOS 0.3-dev | Xilian-32 | Tang Nano 20K | 8 MiB SDRAM\r\n",
        b"\r\nReturning to ROM\r\n",
    ], tx
    print(f"ok {source}: verified {len(image) - 16} kernel bytes, info and halt")
    return prefix + bytes(tx)


def replay(build, trace, expected):
    import subprocess
    import tempfile
    from compact_uart import ROOT, compile_cpu

    setup = expected.index(PROMPT) + len(PROMPT)
    with tempfile.TemporaryDirectory(dir=build, prefix="obj_nor_") as tmp:
        work = Path(tmp).resolve()
        (work / "tx.bin").write_bytes(expected)
        (work / "rx.bin").write_bytes(b"info\rhalt\r")
        (work / "nor.bin").write_bytes(trace)
        env = compile_cpu(work, ROOT.parent / "x86_cpu_from_scratch", Path("C:/msys64"), True, True)
        print("Replaying", len(trace) // 2, "NOR port operations", flush=True)
        subprocess.run([work / "obj/sim.exe", (build / "spi_hd.bin").resolve(), "rx.bin", "tx.bin",
                        str(setup), "--nor", "nor.bin"], cwd=work, env=env, check=True, timeout=1800)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--build", type=Path, default=IMAGE.parent)
    parser.add_argument("--require-large", action="store_true", help="require a kernel payload above 128 KiB")
    parser.add_argument("--rtl", action="store_true", help="replay slot C on compact RTL")
    args = parser.parse_args()
    if not __debug__:
        parser.error("HD boot tests require assertions. Remove -O/-OO and unset PYTHONOPTIMIZE.")
    stage = (args.build / "spi_hd.bin").read_bytes()
    slot = (args.build / "slot_c.bin").read_bytes()
    image = (args.build / "XOSHD.BIN").read_bytes()
    assert 0 < len(stage) <= 12288 and 16 < len(slot) <= SLOT
    assert unpack_from("<4sIII", image) == (b"XOS1", ENTRY, len(image) - 16, crc32(image[16:]))
    assert 16 < len(image) <= MAX_KERNEL + 16
    if len(image) > SLOT:
        assert unpack_from("<4sIII", slot) == (b"XLC1", len(image), len(slot) - 16, crc32(slot[16:]))
    else:
        assert slot == image
    if args.require_large and len(image) - 16 <= SLOT:
        parser.error("expected a kernel payload above 128 KiB")
    check_guests(args.build, image, slot)
    trace = bytearray() if args.rtl else None
    expected = exercise(stage, slot, image, "C", trace)
    for source in ("S", "legacy", "sd-retry", "sd-short-recovery", "sd-size-limit", "sd-both-bad",
                   "wrong-capacity", "fallback", "fallback-B", "fallback-A", "retry-A", "partial-B",
                   "wait-C", "timeout-B", "force-A", "force-B", "bad-A", "bad-B",
                   "auto-all-bad", "U"):
        exercise(stage, slot, image, source)
    check_desktop(image)
    if args.rtl:
        replay(args.build, trace, expected)
    print("XILIANOS HD BOOT I386 PASS")


if __name__ == "__main__":
    main()
