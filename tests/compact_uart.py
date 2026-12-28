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


def compile_cpu(directory, hardware, msys):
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
                    "-Wall", "-Wno-DECLFILENAME", "-Wno-UNUSEDPARAM",
                    "-CFLAGS", abi, "-LDFLAGS", abi + " -static", "--Mdir", "obj", "-o", "sim.exe",
                    *(Path(f).name for f in rtl), "compact_uart.cpp"],
                   cwd=directory, env=env, check=True, timeout=240)
    return env


def run(directory, hardware, msys, hello):
    kernel = BUILD / "XilianOS.bin"
    (directory / "kernel.bin").write_bytes(read(kernel))
    rx = bytearray()
    tx = bytearray(b"XilianOS 0.3-dev\r\nType help for commands.\r\n")

    def command(line, response, packet=b""):
        rx.extend(line.encode("ascii") + b"\r" + packet)
        tx.extend(b"\x1exos> \r\n" + response.encode("ascii") + b"\r\n")

    def upload(filename, args, result):
        data = read(BUILD / filename)
        header = f"{len(data):08X}{crc32(data):08X}".encode("ascii")
        flow = "NEXT\r\n" * ((len(data) + 511) // 512)
        command("linux :uart" + args, "XOS ELF1\r\n" + flow + "ELF OK\r\n" + result + "\r\nExit 0",
                header + data.hex().upper().encode("ascii"))

    command("run :idt", "IDT OK: INT3 INTO 80 81 FF\r\nExit 0")
    upload("PIE.ELF", "", "i386 PIE OK")
    upload("DEVICES.ELF", "", "i386 devices OK")
    if hello:
        upload("makepkg_hello.elf", " -g XilianOS", "XilianOS")
    command("halt", "Returning to ROM")
    (directory / "rx.bin").write_bytes(rx)
    (directory / "tx.bin").write_bytes(tx)
    env = compile_cpu(directory, hardware, msys)
    subprocess.run([directory / "obj/sim.exe", "kernel.bin", "rx.bin", "tx.bin"],
                   env=env, cwd=directory, check=True, timeout=300)
    print("XILIANOS COMPACT RTL UART PASS")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--hardware", type=Path, default=Path("C:/Tools/x86_cpu_from_scratch"))
    parser.add_argument("--msys", type=Path, default=Path("C:/msys64"))
    parser.add_argument("--hello", action="store_true", help="also run the cross-built GNU Hello")
    opts = parser.parse_args()
    work = Path(tempfile.mkdtemp(dir=BUILD, prefix="obj_compact_"))
    print("RTL simulation directory", work, flush=True)
    run(work, opts.hardware, opts.msys.resolve(), opts.hello)
