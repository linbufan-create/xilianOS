# SPDX-License-Identifier: GPL-3.0-only
"""Run a built Tang kernel and real i386 ELF transfers on Xilian-32 compact RTL."""
import argparse
from hashlib import sha256
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
from zlib import crc32

ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT / "build"


def read(path):
    data = path.read_bytes()
    print(path.name, "SHA256", sha256(data).hexdigest(), flush=True)
    return data


def compile_cpu(directory, hardware, msys, gs_tls, reg_bitops):
    env = dict(os.environ, VERILATOR_ROOT=str(msys / "ucrt64/share/verilator"))
    env["PATH"] = os.pathsep.join([str(msys / "ucrt64/bin"), str(msys / "usr/bin"), env["PATH"]])
    rtl = ["rtl/xilian32_" + name + ".sv" for name in ("pkg", "dec_pkg", "decoder", "regfile", "alu")]
    rtl.extend(["fpga/rtl/xilian32_muldiv_iter.sv", "fpga/rtl/xilian32_compact.sv"])
    for path in rtl:
        (directory / Path(path).name).write_bytes(read(hardware / path))
    shutil.copyfile(ROOT / "tests/compact_uart.cpp", directory / "compact_uart.cpp")
    # Use the assembler and linker next to g++, including their local DLLs.
    abi = "-D_GLIBCXX_USE_CXX11_ABI=0 -B" + (msys / "ucrt64/bin").as_posix() + "/"
    subprocess.run([msys / "ucrt64/bin/verilator_bin.exe", "--cc", "--exe", "--build", "-j", "4",
                    "--top-module", "xilian32_compact", "-GEXTERNAL_RAM=1'b1", "-GUNIFIED=1'b1",
                    *(["-GGS_TLS=1'b1"] if gs_tls else []),
                    *(["-GREG_BITOPS=1'b1"] if reg_bitops else []),
                    "-Wall", "-Wno-DECLFILENAME", "-Wno-UNUSEDPARAM",
                    "-CFLAGS", abi, "-LDFLAGS", abi + " -static", "--Mdir", "obj", "-o", "sim.exe",
                    *(Path(f).name for f in rtl), "compact_uart.cpp"],
                   cwd=directory, env=env, check=True, timeout=240)
    return env


def run(directory, opts):
    kernel = BUILD / ("embedded.bin" if opts.embedded else "XilianOS.bin")
    (directory / "kernel.bin").write_bytes(read(kernel))
    rx = bytearray()
    tx = bytearray()
    if opts.embedded:
        tx.extend(b"XOS EMBEDDED BOOT\r\nEmbedded XOS1 CRC OK\r\n")
    tx.extend(b"XilianOS 0.3-dev\r\nType help for commands.\r\n")

    def command(line, response, packet=b""):
        rx.extend(line.encode("ascii") + b"\r" + packet)
        tx.extend(b"\x1exos> \r\n" + response.encode("ascii") + b"\r\n")

    def upload(filename, args, result, success=True):
        data = read(BUILD / filename)
        header = f"{len(data):08X}{crc32(data):08X}".encode("ascii")
        flow = "NEXT\r\n" * ((len(data) + 511) // 512)
        if success:
            result += "\r\nExit 0"
        command("linux :uart" + args, "XOS ELF1\r\n" + flow + "ELF OK\r\n" + result,
                header + data.hex().upper().encode("ascii"))

    command("run :idt", "IDT OK: INT3 INTO 80 81 FF\r\nExit 0")
    if opts.embedded:
        command("linux :abi", "i386 stack envp auxv regs errno OK\r\nExit 37")
        command("linux :files /ram", "i386 files OK\r\nExit 0")
        command("linux :memory /ram", "i386 memory OK\r\nExit 0")
    else:
        upload("PIE.ELF", "", "i386 PIE OK")
        upload("DEVICES.ELF", "", "i386 devices OK")
    if opts.relative:
        for _ in range(2):
            upload("REL.ELF", "", "i386 relative PIE OK")
    if opts.gs_tls:
        for _ in range(2):
            upload("GS.ELF", " compact", "i386 GS OK")
            upload("MUSLMIN.ELF", "", "i386 musl TLS OK")
    if opts.legacy_tls:
        upload("MUSLMIN.ELF", "", "Dynamic linking and TLS are unsupported", success=False)
    if opts.hello:
        upload("makepkg_hello.elf", " -g XilianOS", "XilianOS")
    if opts.xdump:
        command("write /ram/test XOS!", "OK")
        upload("makepkg_xdump.elf", " -w 4 /ram/test", "00000000  58 4f  53 21  |XOS!|\r\n00000004")
    if opts.urlencode:
        command("write /ram/raw a+b%21%0a", "OK")
        upload("makepkg_urlencode.elf", " -f /ram/raw", "a%2bb%2521%250a")
        upload("makepkg_urlencode.elf", " -f /ram/raw -d", "a b!")
    if opts.ddate:
        upload("makepkg_ddate.elf", " 1 1 2026", "Sweetmorn, Chaos 1, 3192 YOLD")
        upload("makepkg_ddate.elf", " 29 2 2024", "St. Tib's Day, 3190 YOLD")
        upload("makepkg_ddate.elf", " 29 2 2023", "Invalid date -- out of range\r\nExit 255", success=False)
    if opts.grepcidr:
        command("write /ram/ip 192.0.2.7", "OK")
        upload("makepkg_grepcidr.elf", " -c 192.0.2.0/24 /ram/ip", "1")
        upload("makepkg_grepcidr.elf", " -c 192.0.2.8 /ram/ip", "0\r\nExit 1", success=False)
    if opts.poll or opts.reg_bitops:
        probe = "POLL_BITS.ELF" if opts.reg_bitops else "POLL.ELF"
        upload(probe, "", "i386 poll OK")
        upload(probe, " -e", "i386 poll errors OK")
        upload(probe, " -t", "i386 poll time OK")
    if opts.remap:
        command("cd /ram", "OK")
        upload("REMAP.ELF", "", "i386 remap OK")
        command("ls /ram/.remap", "Not found")
    if opts.fex:
        command("write /ram/fields red:green:blue", "OK")
        upload("makepkg_fex.elf", " -f /ram/fields :2", "green")
        upload("makepkg_fex.elf", " -f /ram/fields :{1,-1}", "red:blue")
        command("cat /ram/fields", "red:green:blue")
        command("rm /ram/fields", "OK")
    if opts.filemap:
        command("cd /ram", "OK")
        upload("FILEMAP.ELF", "", "i386 filemap OK")
        command("ls /ram/.filemap", "Not found")
    if opts.qprint:
        command("write /ram/qp X=69lian=21", "OK")
        upload("makepkg_qprint.elf", " -d /ram/qp", "Xilian!")
        upload("makepkg_qprint.elf", " -e /ram/qp", "X=3D69lian=3D21=")
        command("cat /ram/qp", "X=69lian=21")
        command("rm /ram/qp", "OK")
    if opts.csvquote:
        command("write /ram/csv 1,Qa,bQ", "OK")
        upload("makepkg_csvquote.elf", " -q Q /ram/csv", "1,Qa\x1fbQ")
        command("cat /ram/csv", "1,Qa,bQ")
    if opts.hexd:
        command("write /ram/hex XOS!", "OK")
        upload("makepkg_hexd.elf", " -p -w4 /ram/hex", "    0000  58 4f 53 21  XOS!")
    if opts.coop:
        upload("COOP.ELF", "", "i386 coop OK")
        if opts.gs_tls:
            upload("COOP.ELF", " -t", "i386 coop TLS OK")
    if opts.pipe:
        upload("PIPE.ELF", "", "i386 pipe OK")
    if opts.minised:
        command("write /ram/msg red-red", "OK")
        upload("makepkg_minised.elf", " s/red/blue/g /ram/msg", "blue-blue")
        upload("makepkg_minised.elf", " s/red/blue/ /ram/msg", "blue-red")
        command("cat /ram/msg", "red-red")
    if opts.fork:
        upload("FORK.ELF", "", "i386 fork wait OK")
        command("ls /ram/.fork-data", "Not found")
        upload("SPAWN.ELF", " /ram/missing",
               "spawn: cannot execute\r\nchild exit 127\r\nExit 127", success=False)
    if opts.execve:
        upload("EXECINIT.ELF", "", "exec target ready")
        upload("EXEC.ELF", " /ram", "i386 execve OK")
        command("rm /ram/child", "OK")
        command("linux :abi", "i386 stack envp auxv regs errno OK\r\nExit 37")
    setup = []
    if opts.auto_aur:
        rot13, bits = opts.auto_aur
        upload(rot13.resolve() / "rot13.elf", " XilianOS", "KvyvnaBF ")
        upload(bits.resolve() / "bitsample.elf", "", "3 28")
    if opts.auto_tools:
        hexd, xdump, minised, depcheck = (p.resolve() for p in opts.auto_tools)
        command("write /ram/hex XOS!", "OK")
        upload(hexd / "hexd.elf", " -p -w 4 /ram/hex", "    0000  58 4f 53 21  XOS!")
        upload(xdump / "xdump.elf", " -w 4 /ram/hex", "00000000  58 4f  53 21  |XOS!|\r\n00000004")
        upload(minised / "minised.elf", " s/XOS/XilianOS/ /ram/hex", "XilianOS!")
        upload(depcheck / "depcheck.elf", "", "resolved 42")
        command("rm /ram/hex", "OK")
    if opts.cc:
        upload("CC.ELF", " XilianOS", "XilianOS: 8 bytes, 4 vowels")
        upload("CC.ELF", ' "Tang Nano"', "Tang Nano: 9 bytes, 3 vowels")
        upload("CC.ELF", "", "usage: words TEXT\r\nExit 2", success=False)
    if opts.bgrep:
        command("write /ram/bytes XOS-XOS", "OK")
        upload("makepkg_bgrep.elf", " -c 584f53 /ram/bytes", "2")
        upload("makepkg_bgrep.elf", " -b 58??53 /ram/bytes", "00000000\r\n00000004")
        upload("makepkg_bgrep.elf", " -c 00 /ram/bytes", "0\r\nExit 1", success=False)
    if opts.dyn_packages:
        upload("pacman_bootstrap.elf", "", "pacman 3.5.4-1 staged in RAMFS")
        upload("pm_xosdyn.elf", " put", "Saved /ram/local.pkg.tar")
        command("pacman -U --noconfirm /ram/local.pkg.tar", "installed xosdyn 1.0-1\r\nExit 0")
        command("rm /ram/local.pkg.tar", "OK")
        setup = [str(len(tx))]
        command("linux /ram/bin/ld-xos /ram/bin/dyn 7", "dynamic 42\r\nExit 0")
        command("linux /ram/bin/ld-xos /ram/bin/dyn 4", "dynamic 39\r\nExit 0")
        command("linux /ram/bin/ld-xos /ram/bin/dyn x", "Exit 2")
        command("pacman -Qkk xosdyn", "xosdyn: 3 total files, 0 altered files\r\nExit 0")
        command("pacman -R --noconfirm xosdyn", "removed xosdyn 1.0-1\r\nExit 0")
        command("pacman -Q", "pacman 3.5.4-1\r\nExit 0")
    if opts.fex_packages:
        upload("pacman_bootstrap.elf", "", "pacman 3.5.4-1 staged in RAMFS")
        upload("pm_fex.elf", " put", "Saved /ram/local.pkg.tar")
        command("pacman -U --noconfirm /ram/local.pkg.tar", "installed fex 2.0.0-1\r\nExit 0")
        command("rm /ram/local.pkg.tar", "OK")
        setup = [str(len(tx))]
        command("cd /ram/bin", "OK")
        upload("PIPELINE.ELF", " pacman -Q fex | fex 2", "2.0.0-1")
        command("cd /ram", "OK")
        command("pacman -Qkk fex", "fex: 1 total file, 0 altered files\r\nExit 0")
        command("pacman -R --noconfirm fex", "removed fex 2.0.0-1\r\nExit 0")
        command("pacman -Q", "pacman 3.5.4-1\r\nExit 0")
    if opts.filemap_packages:
        upload("pacman_bootstrap.elf", "", "pacman 3.5.4-1 staged in RAMFS")
        upload("pm_qprint.elf", " put", "Saved /ram/local.pkg.tar")
        command("pacman -U --noconfirm /ram/local.pkg.tar", "installed qprint 1.1-1\r\nExit 0")
        command("rm /ram/local.pkg.tar", "OK")
        setup = [str(len(tx))]
        upload("FILEMAP.ELF", " -p /ram/bin/qprint", "i386 mapped ELF OK")
        command("write /ram/qp X=69lian=21", "OK")
        command("linux /ram/bin/qprint -d /ram/qp", "Xilian!\r\nExit 0")
        command("pacman -Qkk qprint", "qprint: 1 total file, 0 altered files\r\nExit 0")
        command("pacman -R --noconfirm qprint", "removed qprint 1.1-1\r\nExit 0")
        command("pacman -Q", "pacman 3.5.4-1\r\nExit 0")
    if opts.stream_packages:
        upload("COOP.ELF", " -f", "i386 rows ready")
        upload("pacman_bootstrap.elf", "", "pacman 3.5.4-1 staged in RAMFS")
        for name in ("xostext 1.0-1", "minised 1.16-2"):
            upload("pm_" + name.split()[0] + ".elf", " put", "Saved /ram/local.pkg.tar")
            command("pacman -U --noconfirm /ram/local.pkg.tar", "installed " + name + "\r\nExit 0")
            command("rm /ram/local.pkg.tar", "OK")
        command("cd /ram/bin", "OK")
        setup = [str(len(tx))]
        upload("PIPELINE.ELF", " -s cat /ram/rows | minised -n 600p", "red-red")
        command("cd /ram", "OK")
        command("rm /ram/rows", "OK")
    if opts.pipe_packages:
        upload("pacman_bootstrap.elf", "", "pacman 3.5.4-1 staged in RAMFS")
        upload("pm_minised.elf", " put", "Saved /ram/local.pkg.tar")
        command("pacman -U --noconfirm /ram/local.pkg.tar", "installed minised 1.16-2\r\nExit 0")
        command("pacman -Qkk minised", "minised: 1 total file, 0 altered files\r\nExit 0")
        command("cd /ram/bin", "OK")
        upload("PIPELINE.ELF", " pacman -Q minised | minised s/minised/XOS/", "XOS 1.16-2")
        command("cd /ram", "OK")
        command("pacman -R --noconfirm minised", "removed minised 1.16-2\r\nExit 0")
        command("pacman -Q", "pacman 3.5.4-1\r\nExit 0")
    if opts.fork_packages:
        upload("pacman_bootstrap.elf", "", "pacman 3.5.4-1 staged in RAMFS")
        upload("pm_ddate.elf", " put", "Saved /ram/local.pkg.tar")
        upload("SPAWN.ELF", " /ram/bin/pacman -U --noconfirm /ram/local.pkg.tar",
               "installed ddate 0.2.2-3\r\nchild exit 0")
        command("pacman -Qkk ddate", "ddate: 1 total file, 0 altered files\r\nExit 0")
        upload("SPAWN.ELF", " /ram/bin/ddate 29 2 2024", "St. Tib's Day, 3190 YOLD\r\nchild exit 0")
        upload("SPAWN.ELF", " /ram/bin/ddate 29 2 2023",
               "Invalid date -- out of range\r\nchild exit 255\r\nExit 255", success=False)
        command("pacman -R --noconfirm ddate", "removed ddate 0.2.2-3\r\nExit 0")
        command("pacman -Q", "pacman 3.5.4-1\r\nExit 0")
    if opts.exec_packages:
        # Keep this profile separate from --repo to fit the RTL cycle budget.
        upload("pacman_bootstrap.elf", "", "pacman 3.5.4-1 staged in RAMFS")
        upload("pm_grepcidr.elf", " put", "Saved /ram/local.pkg.tar")
        upload("REPLACE.ELF", " /ram/bin/pacman -U --noconfirm /ram/local.pkg.tar",
               "installed grepcidr 2.0-1")
        upload("REPLACE.ELF", " /ram/bin/pacman -Qkk grepcidr",
               "grepcidr: 1 total file, 0 altered files")
        command("write /ram/line 192.0.2.7", "OK")
        upload("REPLACE.ELF", " /ram/bin/grepcidr -c 192.0.2.7 /ram/line", "1")
        upload("REPLACE.ELF", " /ram/bin/grepcidr -c 192.0.2.8 /ram/line",
               "0\r\nExit 1", success=False)
        upload("REPLACE.ELF", " /ram/bin/pacman -R --noconfirm grepcidr",
               "removed grepcidr 2.0-1")
        command("pacman -Q", "pacman 3.5.4-1\r\nExit 0")
    if opts.repo:
        upload("pm_aur.elf", " init 12345678", "Repository ready")
        upload("pm_aur.elf", " clean 12345678", "Repository removed")
        command("ls /ram/t12345678", "Not found")
    command("halt", "Returning to ROM")
    (directory / "rx.bin").write_bytes(rx)
    (directory / "tx.bin").write_bytes(tx)
    env = compile_cpu(directory, opts.hardware, opts.msys.resolve(), opts.gs_tls, opts.reg_bitops)
    subprocess.run([directory / "obj/sim.exe", "kernel.bin", "rx.bin", "tx.bin", *setup],
                   env=env, cwd=directory, check=True, timeout=300)
    print("XILIANOS COMPACT RTL UART PASS")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--hardware", type=Path, default=Path("C:/Tools/x86_cpu_from_scratch"))
    parser.add_argument("--msys", type=Path, default=Path("C:/msys64"))
    parser.add_argument("--hello", action="store_true", help="also run the cross-built GNU Hello")
    parser.add_argument("--xdump", action="store_true", help="also test xdump on a RAMFS file")
    parser.add_argument("--urlencode", action="store_true", help="encode and decode a RAMFS file")
    parser.add_argument("--ddate", action="store_true", help="run the calendar port on explicit dates")
    parser.add_argument("--grepcidr", action="store_true", help="test the offline text filter")
    parser.add_argument("--reg-bitops", action="store_true", help="test compiler-generated BTS with REG_BITOPS")
    parser.add_argument("--poll", action="store_true", help="check poll, select and time64 layouts")
    parser.add_argument("--remap", action="store_true", help="resize and move private anonymous pages")
    parser.add_argument("--fex", action="store_true", help="extract single and grouped fields")
    parser.add_argument("--filemap", action="store_true", help="check private file mappings and fork")
    parser.add_argument("--qprint", action="store_true", help="decode and encode quoted-printable data")
    parser.add_argument("--csvquote", action="store_true", help="check the quoted CSV field bytes")
    parser.add_argument("--hexd", action="store_true", help="exercise plain hexd output")
    parser.add_argument("--coop", action="store_true", help="test yield, blocked pipes and live wait")
    parser.add_argument("--pipe", action="store_true", help="exercise Linux pipes, I/O and fork")
    parser.add_argument("--minised", action="store_true", help="exercise the text editor on RAMFS")
    parser.add_argument("--fork", action="store_true", help="exercise i386 fork, exit and wait")
    parser.add_argument("--execve", action="store_true", help="replace a running guest via int 80h")
    package_mode = parser.add_mutually_exclusive_group()
    package_mode.add_argument("--repo", action="store_true", help="stage and remove the reviewed repository")
    parser.add_argument("--auto-aur", type=Path, nargs=2, metavar=("ROT13_DIR", "BITS_DIR"),
                        help="run automatic rot13 and bitsample binaries")
    parser.add_argument("--auto-tools", nargs=4, type=Path, metavar=("HEXD", "XDUMP", "MINISED", "DEPCHECK"),
                        help="automatic build directories for three file tools and the dependency fixture")
    parser.add_argument("--cc", action="store_true", help="run the C compiler compatibility sample")
    parser.add_argument("--bgrep", action="store_true", help="search binary data for hex patterns")
    package_mode.add_argument("--dyn-packages", action="store_true",
                              help="install and run a dynamic PIE, interpreter and library")
    package_mode.add_argument("--fex-packages", action="store_true",
                              help="install fex, pipe a pacman query through it and remove it")
    package_mode.add_argument("--filemap-packages", action="store_true",
                              help="install qprint, map its ELF, run it and check removal")
    package_mode.add_argument("--stream-packages", action="store_true",
                              help="install xostext and minised, then stream a 5000-byte file")
    package_mode.add_argument("--pipe-packages", action="store_true",
                              help="pipe a pacman query to the installed minised program")
    package_mode.add_argument("--fork-packages", action="store_true",
                              help="fork pacman and the installed calendar program")
    package_mode.add_argument("--exec-packages", action="store_true",
                              help="use execve to install, check, run and remove grepcidr")
    profile = parser.add_mutually_exclusive_group()
    profile.add_argument("--legacy-tls", action="store_true", help="reject PT_TLS on unextended RTL")
    profile.add_argument("--gs-tls", action="store_true", help="build GS_TLS and run two static TLS probes")
    parser.add_argument("--embedded", action="store_true", help="boot the compressed C2 shell instead")
    parser.add_argument("--relative", action="store_true", help="run the self-relocating PIE twice")
    opts = parser.parse_args()
    if opts.embedded and (opts.auto_aur or opts.auto_tools or opts.reg_bitops or opts.poll or opts.csvquote or opts.coop or opts.hexd or opts.pipe
                          or opts.remap or opts.fex or opts.fex_packages or opts.bgrep or opts.dyn_packages or opts.cc
                          or opts.filemap or opts.qprint or opts.filemap_packages
                          or opts.stream_packages or opts.pipe_packages
                          or opts.minised or opts.fork_packages or opts.fork
                          or opts.ddate or opts.relative or opts.gs_tls or opts.legacy_tls or opts.hello or opts.xdump
                          or opts.urlencode or opts.repo or opts.grepcidr or opts.execve or opts.exec_packages):
        parser.error("the embedded shell does not provide the UART ELF transfer command")
    work = Path(tempfile.mkdtemp(dir=BUILD, prefix="obj_compact_"))
    print("RTL simulation directory", work, flush=True)
    run(work, opts)
