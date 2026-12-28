# SPDX-License-Identifier: GPL-3.0-only
"""Boot the CD with BIOS and GRUB, then check the real XilianOS COM1 shell."""
import argparse
from hashlib import sha256
import os
from pathlib import Path
import select
import subprocess
import time
from zlib import crc32

BUILD = Path(__file__).resolve().parents[1] / "build"
PROMPT = b"\x1exos> "


class Serial:
    def __init__(self, vm):
        self.vm = vm
        self.pending = b""

    def until(self, marker, timeout=10):
        end = time.monotonic() + timeout
        while marker not in self.pending:
            delay = end - time.monotonic()
            if delay <= 0 or not select.select([self.vm.stdout], [], [], delay)[0]:
                raise TimeoutError(f"Expected {marker!r}, serial tail: {self.pending[-500:]!r}")
            chunk = os.read(self.vm.stdout.fileno(), 4096)
            if not chunk or len(self.pending) > 262144:
                raise RuntimeError(f"Unexpected serial stream: {self.pending[-500:]!r}")
            self.pending += chunk
        response, _, self.pending = self.pending.partition(marker)
        return response

    def send(self, data):
        self.vm.stdin.write(data)
        self.vm.stdin.flush()

    def expect(self, marker, expected):
        received = self.until(marker)
        if received != expected:
            raise AssertionError(f"Expected {expected!r}, got {received!r}")

    def command(self, command, expected):
        self.send(command.encode("ascii") + b"\r")
        self.expect(PROMPT, command.encode("ascii") + b"\r\n" + expected.encode("ascii") + b"\r\n")
        print("ok", command, repr(expected), flush=True)

    def upload(self, filename, args, expected, status=0):
        data = (BUILD / filename).read_bytes()
        cmd = "linux :uart" + args
        print(cmd, filename, "SHA256", sha256(data).hexdigest(), flush=True)
        self.send(cmd.encode("ascii") + b"\r")
        self.expect(b"XOS ELF1\r\n", cmd.encode("ascii") + b"\r\n")
        self.send(f"{len(data):08X}{crc32(data):08X}".encode("ascii"))
        for offset in range(0, len(data), 512):
            self.expect(b"NEXT\r\n", b"")
            if offset == 512:
                time.sleep(0.10)  # Emulate a sender paused between two blocks.
            self.send(data[offset:offset+512].hex().upper().encode("ascii"))
        self.expect(PROMPT, b"ELF OK\r\n" + expected.encode("ascii") + f"\r\nExit {status}\r\n".encode("ascii"))
        print("ok", expected, flush=True)


def test(serial, packages, aur, musl, gs_tls, relative, execve, grepcidr, fork, ddate, pipe, coop, hexd, poll, csvquote, filemap, qprint, remap, fex, bgrep, dyn, cc):
    banner = serial.until(PROMPT, timeout=35)
    if b"XilianOS (i386" not in banner or not banner.endswith(
            b"XilianOS Multiboot v1 OK\r\nXilianOS 0.3-dev\r\nType help for commands.\r\n"):
        raise AssertionError(f"Unexpected GRUB or OS banner: {banner[-900:]!r}")
    print("GRUB COM1", repr(banner[-320:]), flush=True)
    serial.command("info", "XilianOS 0.3-dev | i386 PC | Multiboot v1 | COM1 115200")
    serial.send(b"pwx\x08d\r")
    serial.expect(PROMPT, b"pwx\b \bd\r\n/ram\r\n")
    serial.command("pwd", "/ram")
    serial.command("mounts", "/ram RAMFS rw volatile\r\n/dev DEVFS devices")
    serial.command("ls /dev", "<CHR> null\r\n<CHR> zero\r\n<CHR> full")
    serial.command("write /dev/null discard", "OK")
    serial.command("write /dev/full discard", "No space left")
    serial.command("write /ram/pc hello", "OK")
    serial.command("cat /ram/pc", "hello")
    serial.command("run :idt", "IDT OK: INT3 INTO 80 81 FF\r\nExit 0")
    serial.command("run :int80", "INT 80h OK\r\nstderr\r\nbrk OK\r\nExit 42")
    serial.send(b"run :sys -\r")
    serial.expect(b"\x1eread> ", b"run :sys -\r\n")
    serial.send(b"serial echo\r")
    serial.expect(PROMPT, b"serial echo\r\nserial echo\r\nExit 0\r\n")
    serial.command("linux :abi", "i386 stack envp auxv regs errno OK\r\nExit 37")
    serial.command("linux :files /ram", "i386 files OK\r\nExit 0")
    serial.command("linux :memory /ram", "i386 memory OK\r\nExit 0")
    for _ in range(2):  # The next process must find every TLS slot free.
        serial.upload("pc/TLS.ELF", "", "i386 TLS GS OK")
    serial.upload("pc/PIE.ELF", "", "i386 PIE OK")
    serial.upload("pc/DEVICES.ELF", "", "i386 devices OK")
    if relative:
        for _ in range(2):
            serial.upload("REL.ELF", "", "i386 relative PIE OK")
    if gs_tls:
        for _ in range(2):
            serial.upload("GS.ELF", "", "i386 GS OK")
            serial.upload("MUSLMIN.ELF", "", "i386 musl TLS OK")
    if musl:
        for _ in range(2):
            serial.upload("pc/MUSL.ELF", " check", "i386 musl OK")
    if execve:
        serial.upload("EXECINIT.ELF", "", "exec target ready")
        for _ in range(2):
            serial.upload("EXEC.ELF", " /ram", "i386 execve OK")
        serial.command("rm /ram/child", "OK")
        serial.command("linux :abi", "i386 stack envp auxv regs errno OK\r\nExit 37")
    if fork:
        for _ in range(2):
            serial.upload("FORK.ELF", "", "i386 fork wait OK")
            serial.command("ls /ram/.fork-data", "Not found")
        serial.upload("SPAWN.ELF", " /ram/missing", "spawn: cannot execute\r\nchild exit 127", 127)
    if pipe:
        serial.upload("PIPE.ELF", "", "i386 pipe OK")
    if poll:
        serial.upload("POLL.ELF", "", "i386 poll OK")
        serial.upload("POLL.ELF", " -e", "i386 poll errors OK")
        serial.upload("POLL.ELF", " -t", "i386 poll time OK")
    if remap:
        serial.command("cd /ram", "OK")
        serial.upload("REMAP.ELF", "", "i386 remap OK")
        serial.command("ls /ram/.remap", "Not found")
    if cc:
        serial.upload("CC.ELF", " XilianOS", "XilianOS: 8 bytes, 4 vowels")
        serial.upload("CC.ELF", ' "Tang Nano"', "Tang Nano: 9 bytes, 3 vowels")
        serial.upload("CC.ELF", "", "usage: words TEXT", 2)
    if fex:
        serial.command("write /ram/fields red:green:blue", "OK")
        serial.upload("makepkg_fex.elf", " -f /ram/fields :2", "green")
        serial.upload("makepkg_fex.elf", " -f /ram/fields :{1,-1}", "red:blue")
        serial.command("cat /ram/fields", "red:green:blue")
    if filemap:
        serial.command("cd /ram", "OK")
        serial.upload("FILEMAP.ELF", "", "i386 filemap OK")
        serial.command("ls /ram/.filemap", "Not found")
    if qprint:
        serial.command("write /ram/qp X=69lian=21", "OK")
        serial.upload("makepkg_qprint.elf", " -d /ram/qp", "Xilian!")
        serial.upload("makepkg_qprint.elf", " -e /ram/qp", "X=3D69lian=3D21=")
        serial.command("cat /ram/qp", "X=69lian=21")
    if csvquote:
        serial.command("write /ram/csv 1,Qa,bQ", "OK")
        serial.upload("makepkg_csvquote.elf", " -q Q /ram/csv", "1,Qa\x1fbQ")
        serial.command("cat /ram/csv", "1,Qa,bQ")
    if hexd:
        serial.command("write /ram/hex XOS!", "OK")
        serial.upload("makepkg_hexd.elf", " -p -w4 /ram/hex", "    0000  58 4f 53 21  XOS!")
    if coop:
        serial.upload("COOP.ELF", "", "i386 coop OK")
        serial.upload("COOP.ELF", " -e", "i386 coop retry OK")
        serial.upload("COOP.ELF", " -t", "i386 coop TLS OK")
    if packages or aur or grepcidr or ddate or coop or dyn or bgrep:
        serial.upload("pacman_bootstrap.elf", "", "pacman 3.5.4-1 staged in RAMFS")
        serial.upload("pm_xostext.elf", " put", "Saved /ram/local.pkg.tar")
        serial.command("pacman -U --noconfirm /ram/local.pkg.tar", "installed xostext 1.0-1\r\nExit 0")
        serial.command("pacman -Qkk xostext", "xostext: 2 total files, 0 altered files\r\nExit 0")
        serial.command("linux /ram/bin/cat /ram/pc", "hello\r\nExit 0")
        serial.command("linux /ram/bin/head -n 1 /ram/pm.conf", "[options]\r\nExit 0")
        if coop:
            serial.upload("COOP.ELF", " -f", "i386 rows ready")
            serial.command("rm /ram/local.pkg.tar", "OK")
            serial.upload("pm_minised.elf", " put", "Saved /ram/local.pkg.tar")
            serial.command("pacman -U --noconfirm /ram/local.pkg.tar", "installed minised 1.16-2\r\nExit 0")
            serial.command("cd /ram/bin", "OK")
            serial.upload("PIPELINE.ELF", " -s cat /ram/rows | absent", "pipeline: cannot execute", 127)
            serial.upload("PIPELINE.ELF", " -s cat /ram/rows | minised -n 600p", "red-red")
            serial.command("cd /ram", "OK")
            serial.command("rm /ram/rows", "OK")
            serial.command("pacman -R --noconfirm minised", "removed minised 1.16-2\r\nExit 0")
        serial.command("pacman -R --noconfirm xostext", "removed xostext 1.0-1\r\nExit 0")
        serial.command("pacman -Q", "pacman 3.5.4-1\r\nExit 0")
    if dyn:
        serial.command("rm /ram/local.pkg.tar", "OK")
        serial.upload("pm_xosdyn.elf", " put", "Saved /ram/local.pkg.tar")
        serial.command("pacman -U --noconfirm /ram/local.pkg.tar", "installed xosdyn 1.0-1\r\nExit 0")
        serial.command("linux /ram/bin/ld-xos /ram/bin/dyn 7", "dynamic 42\r\nExit 0")
        serial.command("linux /ram/bin/ld-xos /ram/bin/dyn 4", "dynamic 39\r\nExit 0")
        serial.command("linux /ram/bin/ld-xos /ram/bin/dyn x", "Exit 2")
        serial.command("pacman -Qkk xosdyn", "xosdyn: 3 total files, 0 altered files\r\nExit 0")
        serial.command("pacman -R --noconfirm xosdyn", "removed xosdyn 1.0-1\r\nExit 0")
    if bgrep:
        serial.command("rm /ram/local.pkg.tar", "OK")
        serial.upload("pm_bgrep.elf", " put", "Saved /ram/local.pkg.tar")
        serial.command("pacman -U --noconfirm /ram/local.pkg.tar", "installed bgrep 1.0-1\r\nExit 0")
        serial.command("write /ram/bytes XOS-XOS", "OK")
        serial.command("linux /ram/bin/bgrep -b 58??53 /ram/bytes", "00000000\r\n00000004\r\nExit 0")
        serial.command("linux /ram/bin/bgrep -c 00 /ram/bytes", "0\r\nExit 1")
        serial.command("pacman -Qkk bgrep", "bgrep: 1 total file, 0 altered files\r\nExit 0")
        serial.command("pacman -R --noconfirm bgrep", "removed bgrep 1.0-1\r\nExit 0")
    if aur and fex:
        serial.command("rm /ram/local.pkg.tar", "OK")
        serial.upload("pm_fex.elf", " put", "Saved /ram/local.pkg.tar")
        serial.command("pacman -U --noconfirm /ram/local.pkg.tar", "installed fex 2.0.0-1\r\nExit 0")
        serial.command("linux /ram/bin/fex -f /ram/fields :2", "green\r\nExit 0")
        if pipe:
            serial.command("cd /ram/bin", "OK")
            serial.upload("PIPELINE.ELF", " pacman -Q fex | fex 2", "2.0.0-1")
            serial.command("cd /ram", "OK")
        serial.command("pacman -Qkk fex", "fex: 1 total file, 0 altered files\r\nExit 0")
        serial.command("pacman -R --noconfirm fex", "removed fex 2.0.0-1\r\nExit 0")
    if aur and qprint:
        serial.command("rm /ram/local.pkg.tar", "OK")
        serial.upload("pm_qprint.elf", " put", "Saved /ram/local.pkg.tar")
        serial.command("pacman -U --noconfirm /ram/local.pkg.tar", "installed qprint 1.1-1\r\nExit 0")
        if filemap:
            serial.upload("FILEMAP.ELF", " -p /ram/bin/qprint", "i386 mapped ELF OK")
        serial.command("linux /ram/bin/qprint -d /ram/qp", "Xilian!\r\nExit 0")
        serial.command("pacman -Qkk qprint", "qprint: 1 total file, 0 altered files\r\nExit 0")
        serial.command("pacman -R --noconfirm qprint", "removed qprint 1.1-1\r\nExit 0")
    if aur:
        serial.command("rm /ram/local.pkg.tar", "OK")
        serial.upload("pm_hello.elf", " put", "Saved /ram/local.pkg.tar")
        serial.command("pacman -U --noconfirm /ram/local.pkg.tar", "installed hello 2.12.3-1\r\nExit 0")
        serial.command("pacman -Qkk hello", "hello: 1 total file, 0 altered files\r\nExit 0")
        serial.command("linux /ram/bin/hello", "Hello, world!\r\nExit 0")
        serial.command("linux /ram/bin/hello -t", "hello, world\r\nExit 0")
        serial.command("linux /ram/bin/hello -g XilianOS", "XilianOS\r\nExit 0")
        serial.command("pacman -R --noconfirm hello", "removed hello 2.12.3-1\r\nExit 0")
        serial.command("rm /ram/local.pkg.tar", "OK")
        serial.upload("pm_xdump.elf", " put", "Saved /ram/local.pkg.tar")
        serial.command("pacman -U --noconfirm /ram/local.pkg.tar", "installed xdump 1.0.0-1\r\nExit 0")
        serial.command("pacman -Qkk xdump", "xdump: 1 total file, 0 altered files\r\nExit 0")
        serial.command("linux /ram/bin/xdump -w 4 /ram/pm.conf",
                       "00000000  5b 6f  70 74  |[opt|\r\n00000004  69 6f  6e 73  |ions|\r\n"
                       "00000008  5d 0a         |].|\r\n0000000a\r\nExit 0")
        serial.command("pacman -R --noconfirm xdump", "removed xdump 1.0.0-1\r\nExit 0")
        serial.command("rm /ram/local.pkg.tar", "OK")
        serial.command("pacman -Q", "pacman 3.5.4-1\r\nExit 0")
        serial.upload("pm_aur.elf", " sync", "Repository ready")
        serial.command("pacman -Sl", "offline hello 2.12.3-1\r\noffline urlencode 1.6.0-1\r\n"
                       "offline xdump 1.0.0-1\r\nExit 0")
        serial.command("pacman -S --noconfirm hello urlencode xdump",
                       "installed hello 2.12.3-1\r\ninstalled urlencode 1.6.0-1\r\n"
                       "installed xdump 1.0.0-1\r\nExit 0")
        serial.command("pacman -Qkk hello urlencode xdump", "hello: 1 total file, 0 altered files\r\n"
                       "urlencode: 1 total file, 0 altered files\r\nxdump: 1 total file, 0 altered files\r\nExit 0")
        serial.command("linux /ram/bin/urlencode -f /ram/pm.conf", "%5boptions%5d%0a\r\nExit 0")
        serial.command("write /ram/encoded a+b%21%0a", "OK")
        serial.command("linux /ram/bin/urlencode -f /ram/encoded -d", "a b!\r\nExit 0")
        serial.command("pacman -R --noconfirm hello urlencode xdump",
                       "removed hello 2.12.3-1\r\nremoved urlencode 1.6.0-1\r\n"
                       "removed xdump 1.0.0-1\r\nExit 0")
        serial.command("pacman -Q", "pacman 3.5.4-1\r\nExit 0")
    if grepcidr:
        if not aur:
            serial.command("rm /ram/local.pkg.tar", "OK")
        serial.upload("pm_grepcidr.elf", " put", "Saved /ram/local.pkg.tar")
        serial.command("pacman -U --noconfirm /ram/local.pkg.tar", "installed grepcidr 2.0-1\r\nExit 0")
        serial.command("pacman -Qkk grepcidr", "grepcidr: 1 total file, 0 altered files\r\nExit 0")
        serial.command("write /ram/ip 192.0.2.7", "OK")
        serial.command("linux /ram/bin/grepcidr -c 192.0.2.0/24 /ram/ip", "1\r\nExit 0")
        if execve:
            serial.upload("REPLACE.ELF", " /ram/bin/pacman -Q grepcidr", "grepcidr 2.0-1")
            serial.upload("REPLACE.ELF", " /ram/bin/grepcidr -c 192.0.2.7 /ram/ip", "1")
        serial.command("pacman -R --noconfirm grepcidr", "removed grepcidr 2.0-1\r\nExit 0")
    if ddate:
        if grepcidr or not aur:
            serial.command("rm /ram/local.pkg.tar", "OK")
        serial.upload("pm_ddate.elf", " put", "Saved /ram/local.pkg.tar")
        if fork:
            serial.upload("SPAWN.ELF", " /ram/bin/pacman -U --noconfirm /ram/local.pkg.tar",
                          "installed ddate 0.2.2-3\r\nchild exit 0")
        else:
            serial.command("pacman -U --noconfirm /ram/local.pkg.tar", "installed ddate 0.2.2-3\r\nExit 0")
        serial.command("pacman -Qkk ddate", "ddate: 1 total file, 0 altered files\r\nExit 0")
        serial.command("linux /ram/bin/ddate 1 1 2026", "Sweetmorn, Chaos 1, 3192 YOLD\r\nExit 0")
        if fork:
            serial.upload("SPAWN.ELF", " /ram/bin/ddate 29 2 2024", "St. Tib's Day, 3190 YOLD\r\nchild exit 0")
            serial.upload("SPAWN.ELF", " /ram/bin/ddate 29 2 2023",
                          "Invalid date -- out of range\r\nchild exit 255", 255)
        if pipe:
            serial.command("rm /ram/local.pkg.tar", "OK")
            serial.upload("pm_minised.elf", " put", "Saved /ram/local.pkg.tar")
            serial.command("pacman -U --noconfirm /ram/local.pkg.tar", "installed minised 1.16-2\r\nExit 0")
            serial.command("pacman -Qkk minised", "minised: 1 total file, 0 altered files\r\nExit 0")
            serial.command("cd /ram/bin", "OK")
            serial.upload("PIPELINE.ELF", " ddate 1 1 2026 | minised s/Chaos/XOS/", "Sweetmorn, XOS 1, 3192 YOLD")
            serial.upload("PIPELINE.ELF", " pacman -Q minised | minised s/minised/XOS/", "XOS 1.16-2")
            serial.command("cd /ram", "OK")
            serial.command("pacman -R --noconfirm minised", "removed minised 1.16-2\r\nExit 0")
        serial.command("pacman -R --noconfirm ddate", "removed ddate 0.2.2-3\r\nExit 0")
        serial.command("pacman -Q", "pacman 3.5.4-1\r\nExit 0")
    serial.command("cat /ram/pc", "hello")
    serial.send(b"halt\r")
    serial.expect(b"CPU halted\r\n", b"halt\r\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--packages", action="store_true", help="also send pacman and xostext")
    parser.add_argument("--aur", action="store_true", help="also test the three-port offline AUR repository")
    parser.add_argument("--musl", action="store_true", help="also send the static musl probe")
    parser.add_argument("--gs-tls", action="store_true", help="also run the compact TLS probes")
    parser.add_argument("--execve", action="store_true", help="test Linux process replacement")
    parser.add_argument("--poll", action="store_true", help="check poll, select and time64 layouts")
    parser.add_argument("--remap", action="store_true", help="resize and move private anonymous pages")
    parser.add_argument("--cc", action="store_true", help="exercise xos-cc output on PC")
    parser.add_argument("--dyn", action="store_true", help="install a dynamic PIE and link it explicitly")
    parser.add_argument("--bgrep", action="store_true", help="install bgrep and exercise wildcard matches")
    parser.add_argument("--fex", action="store_true", help="check field extraction and optionally --aur --pipe")
    parser.add_argument("--filemap", action="store_true", help="check private file mappings and fork")
    parser.add_argument("--qprint", action="store_true", help="test qprint directly and optionally with --aur")
    parser.add_argument("--csvquote", action="store_true", help="check the quoted CSV field bytes")
    parser.add_argument("--hexd", action="store_true", help="exercise plain hexd output")
    parser.add_argument("--coop", action="store_true", help="exercise task switches and a streaming pipe")
    parser.add_argument("--pipe", action="store_true", help="check pipe I/O and, with --ddate, minised pipelines")
    parser.add_argument("--fork", action="store_true", help="test i386 fork and wait")
    parser.add_argument("--ddate", action="store_true", help="test the calendar port via pacman")
    parser.add_argument("--grepcidr", action="store_true", help="test grepcidr via pacman")
    parser.add_argument("--relative", action="store_true", help="run the self-relocating PIE twice")
    args = parser.parse_args()
    iso = BUILD / "pc/XilianOS.iso"
    print("BIOS CD", iso, "SHA256", sha256(iso.read_bytes()).hexdigest(), flush=True)
    # No direct kernel injection, network, host block device or board serial port.
    cmd = ["qemu-system-i386", "-machine", "pc,accel=tcg", "-m", "32M", "-display", "none",
           "-nic", "none", "-monitor", "none", "-serial", "stdio", "-no-reboot",
           "-boot", "order=d", "-cdrom", iso]
    with subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE) as vm:
        try:
            test(Serial(vm), args.packages, args.aur, args.musl, args.gs_tls, args.relative,
                 args.execve, args.grepcidr, args.fork, args.ddate, args.pipe, args.coop, args.hexd,
                 args.poll, args.csvquote, args.filemap, args.qprint, args.remap, args.fex, args.bgrep, args.dyn, args.cc)
        finally:
            if vm.poll() is None:
                vm.terminate()
                try:
                    vm.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    vm.kill()
                    vm.wait()
    print("XILIANOS GRUB MULTIBOOT PC PASS")


if __name__ == "__main__":
    main()
