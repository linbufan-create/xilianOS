# SPDX-License-Identifier: GPL-3.0-only
"""Create a pacman archive in an actual XilianOS guest from two raw files."""
import argparse
from pathlib import Path
import subprocess
import sys
import tempfile
from unittest.mock import patch

import boot_i386
from boot_i386 import IMAGE, x86
from uart_elf import cases, packets, transfer

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "ports/aur/guest"))
from stage import stage


def run_rtl(work, indices):
    from compact_uart import compile_cpu

    rx, tx = bytearray(), bytearray(b"XilianOS 0.3-dev\r\nType help for commands.\r\n")
    setup = 0
    for i in indices:
        line, reply = cases[i]
        rx.extend((line + "\r" + packets.get(i, "")).encode("ascii"))
        tx.extend(b"\x1exos> \r\n" + reply.encode("ascii") + b"\r\n")
        if line.startswith("pacman -U"):
            setup = len(tx)
    rx.extend(b"halt\r")
    tx.extend(b"\x1exos> \r\nReturning to ROM\r\n")
    (work / "rx.bin").write_bytes(rx)
    (work / "tx.bin").write_bytes(tx)
    env = compile_cpu(work, ROOT.parent / "x86_cpu_from_scratch", Path("C:/msys64"), False, False)
    subprocess.run([work / "obj/sim.exe", IMAGE, "rx.bin", "tx.bin", str(setup)],
                   cwd=work, env=env, check=True, timeout=300)
    print("XILIANOS NATIVE PACKAGE COMPACT RTL PASS")


def run(directory, tools, rtl):
    reference = (directory / "rot13-3-3-i386.pkg.tar").read_bytes()
    packager = (tools / "xmakepkg.elf").read_bytes()
    inputs = (tools / "inputs.elf").read_bytes()
    if reference in inputs or reference in packager:
        raise AssertionError("A guest ELF embeds the expected archive")
    bootstrap = IMAGE.with_name("pacman_bootstrap.elf").read_bytes()
    if bootstrap.count(IMAGE.with_name("pacman.elf").read_bytes()) != 1:
        raise AssertionError("rebuild pacman_bootstrap.elf")

    def upload(program, reply, status=0):
        transfer(program, f"ELF OK\r\n{reply}\r\nExit {status}")

    replay = [len(cases)]
    upload(bootstrap, "pacman 3.5.4-1 staged in RAMFS")
    cases.append(("write /ram/xsrcinfo invalid", "OK"))
    upload(packager, "Invalid or unsupported /ram/xsrcinfo", 1)
    cases.extend([("ls /ram/local.pkg.tar", "Not found"), ("rm /ram/xsrcinfo", "OK"),
                  ("write /ram/xprogram keep", "OK")])
    upload(inputs, "Input staging refused", 1)
    cases.extend([("cat /ram/xprogram", "keep"), ("ls /ram/xsrcinfo", "Not found"),
                  ("rm /ram/xprogram", "OK")])
    replay.append(len(cases))
    upload(inputs, "Staged /ram/xsrcinfo and /ram/xprogram")
    upload(inputs, "Input staging refused", 1)
    replay.append(len(cases))
    build_command = len(cases)
    upload(packager, "Built rot13 3-3 in /ram/local.pkg.tar")
    upload(packager, "Package write refused", 1)
    install = len(cases)
    cases.extend([
        ("pacman -U --noconfirm /ram/local.pkg.tar", "installed rot13 3-3\r\nExit 0"),
        ("pacman -Qkk rot13", "rot13: 1 total file, 0 altered files\r\nExit 0"),
        ("linux /ram/bin/rot13 XilianOS", "KvyvnaBF \r\nExit 0"),
        ("pacman -R --noconfirm rot13", "removed rot13 3-3\r\nExit 0"),
        ("ls /ram/bin/rot13", "Not found"),
        ("rm /ram/local.pkg.tar", "OK"),
        ("rm /ram/xprogram", "OK"),
    ])
    replay.extend(range(install, len(cases)))
    cases.append(("write /ram/xprogram bad", "OK"))
    upload(packager, "Invalid or oversized /ram/xprogram", 1)
    cases.extend([("ls /ram/local.pkg.tar", "Not found"), ("rm /ram/xsrcinfo", "OK"),
                  ("rm /ram/xprogram", "OK"), ("pacman -Q", "pacman 3.5.4-1\r\nExit 0")])

    # Observe the raw syscall at entry without substituting a host write.
    writes = []
    original = boot_i386.enter_gate

    def observe(cpu, vector, vectors):
        if len(vectors) - 1 == build_command and vector == 0x80 and cpu.reg_read(x86.UC_X86_REG_EAX) == 4:
            n = cpu.reg_read(x86.UC_X86_REG_EDX)
            if n == len(reference):
                writes.append(bytes(cpu.mem_read(cpu.reg_read(x86.UC_X86_REG_ECX), n)))
        original(cpu, vector, vectors)

    with patch.object(boot_i386, "enter_gate", observe):
        boot_i386.boot(IMAGE.read_bytes(), tuple(cases), packets)
    if writes != [reference]:
        raise AssertionError("guest archive differs from the host build")
    print("XILIANOS NATIVE PACKAGE I386 PASS", len(reference), "bytes", flush=True)
    if rtl:
        run_rtl(tools, replay)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, help="xaur --auto rot13 3-3 result")
    parser.add_argument("--rtl", action="store_true", help="also replay the positive path on compact RTL")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(dir=ROOT / "build", prefix="obj_test_aur_guest_") as tmp:
        stage(args.directory.resolve(strict=True), Path(tmp))
        run(args.directory, Path(tmp), args.rtl)
