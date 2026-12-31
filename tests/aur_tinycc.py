# SPDX-License-Identifier: GPL-3.0-only
"""Compile and link inside XilianOS. Optionally exercise a trusted rot13 snapshot."""
import argparse
from pathlib import Path
import subprocess
import tempfile
from zlib import crc32

from grub_pc import BUILD, PROMPT, Serial


def steps(client):
    yield BUILD / "tinycc/stage.elf", "TinyCC SDK ready"
    yield "cd /ram", "OK"
    yield "write g.c int f(void);int main(){return f()+7;}", "OK"
    yield "write h.s .globl f; f: movl $35,%eax; ret", "OK"
    yield "linux /ram/xtcc -c /ram/g.o g.c", "Object OK\r\nExit 0"
    yield "linux /ram/xtcc -c /ram/h.o h.s", "Object OK\r\nExit 0"
    yield "linux /ram/xtcc /ram/y g.o h.o", "Linked ELF32\r\nExit 0"
    yield "linux /ram/y", "Exit 42"
    yield "write /ram/keep unchanged", "OK"
    yield "linux /ram/xtcc /ram/keep g.o h.o", "tcc: error: could not write '/ram/keep'\r\nExit 1"
    yield "cat /ram/keep", "unchanged"
    if client:
        # The courier carries metadata and compressed source, never a rot13 ELF.
        yield client, "Staged /ram/xaur and /ram/aur"
        yield "linux /ram/xaur extract rot13", "Extracted /ram/src/rot13\r\nExit 0"
        yield from package_rot13()


def package_rot13():
    """Consume the source extracted by xaur, from either serial or COM2."""
    yield "linux /ram/xtcc /ram/xprogram /ram/src/rot13/rot13.c", "Linked ELF32\r\nExit 0"
    yield "linux /ram/xprogram XilianOS", "KvyvnaBF \r\nExit 0"
    yield "cp /ram/aur/rot13/.SRCINFO /ram/xsrcinfo", "OK"
    yield BUILD / "tinycc/xmakepkg.elf", "Built rot13 3-3 in /ram/local.pkg.tar"
    yield BUILD / "pacman_bootstrap.elf", "pacman 3.5.4-1 staged in RAMFS"
    yield "pacman -U --noconfirm /ram/local.pkg.tar", "installed rot13 3-3\r\nExit 0"
    yield "pacman -Qkk rot13", "rot13: 1 total file, 0 altered files\r\nExit 0"
    yield "linux /ram/bin/rot13 KvyvnaBF", "XilianOS \r\nExit 0"
    yield "pacman -R --noconfirm rot13", "removed rot13 3-3\r\nExit 0"


def unicorn(client):
    from boot_i386 import IMAGE, boot
    from uart_elf import cases, packets, transfer
    for cmd, reply in steps(client):
        if isinstance(cmd, Path):
            transfer(cmd.read_bytes(), "ELF OK\r\n" + reply + "\r\nExit 0")
        else:
            cases.append((cmd, reply))
    boot(IMAGE.read_bytes(), tuple(cases), packets, gs_tls=True, timeout_us=60_000_000)


def replay(sequence, kernel=BUILD / "XilianOS.bin", *, sd_trace=None, boot_output=b""):
    # Drive every byte through the unmodified compact CPU, with RAM stalls.
    from compact_uart import ROOT, compile_cpu
    rx = bytearray()
    tx = bytearray(b"XilianOS 0.3-dev\r\nType help for commands.\r\n")
    tx.extend(boot_output)
    setup = len(tx) if boot_output else None
    for cmd, reply in sequence:
        if isinstance(cmd, Path):
            data = cmd.read_bytes()
            rx.extend(b"linux :uart\r")
            rx.extend(f"{len(data):08X}{crc32(data):08X}".encode("ascii"))
            rx.extend(data.hex().upper().encode("ascii"))
            tx.extend(PROMPT + b"\r\nXOS ELF1\r\n")
            tx.extend(b"NEXT\r\n" * ((len(data) + 511) // 512))
            tx.extend(b"ELF OK\r\n" + reply.encode("ascii") + b"\r\nExit 0\r\n")
            if setup is None:
                setup = len(tx)
        else:
            rx.extend(cmd.encode("ascii") + b"\r")
            tx.extend(PROMPT + b"\r\n" + reply.encode("ascii") + b"\r\n")
    rx.extend(b"halt\r")
    tx.extend(PROMPT + b"\r\nReturning to ROM\r\n")
    with tempfile.TemporaryDirectory(dir=BUILD, prefix="obj_xtcc_rtl_") as tmp:
        work = Path(tmp)
        (work / "rx.bin").write_bytes(rx)
        (work / "tx.bin").write_bytes(tx)
        extra = []
        if sd_trace is not None:
            (work / "sd.bin").write_bytes(sd_trace)
            extra.append("sd.bin")
        env = compile_cpu(work, ROOT.parent / "x86_cpu_from_scratch", Path("C:/msys64"), True, True)
        subprocess.run([work / "obj/sim.exe", kernel.resolve(), "rx.bin", "tx.bin",
                        str(setup), "--compiler", *extra], cwd=work, env=env, check=True, timeout=1800)


def qemu_replay(iso, sequence):
    cmd = ["qemu-system-i386", "-machine", "pc,accel=tcg", "-m", "32M",
           "-display", "none", "-nic", "none", "-monitor", "none", "-serial", "stdio",
           "-no-reboot", "-rtc", "base=2024-02-29T12:34:56,clock=vm",
           "-boot", "order=d", "-cdrom", iso]
    with subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE) as vm:
        try:
            serial = Serial(vm)
            if b"XilianOS Multiboot v1 OK" not in serial.until(PROMPT, timeout=35):
                raise AssertionError("missing Multiboot banner")
            serial.upload("tinycc/rtc.elf", "", "RTC realtime OK")
            for cmd, reply in sequence:
                if isinstance(cmd, Path):
                    serial.upload(cmd.resolve(), "", reply)
                else:
                    serial.command(cmd, reply)
        finally:
            vm.terminate()
            vm.wait(timeout=10)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    target = parser.add_mutually_exclusive_group()
    target.add_argument("--rtl", action="store_true", help="replay on compact GS + register bitops RTL")
    target.add_argument("--iso", type=Path, help="run QEMU instead of Unicorn")
    parser.add_argument("--client", type=Path, help="client stage.elf containing rot13 3-3")
    args = parser.parse_args()
    if args.iso:
        qemu_replay(args.iso, steps(args.client))
    elif args.rtl:
        replay(steps(args.client))
    else:
        unicorn(args.client)
    print("XILIANOS TINYCC PASS", "rot13 + pacman" if args.client else "C + asm only")
