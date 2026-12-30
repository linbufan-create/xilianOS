# SPDX-License-Identifier: GPL-3.0-only
"""Run the same auto-profile test ELF on Linux i386 and XilianOS."""
from argparse import Namespace
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import xos_cc as cc

EXPECTED = "00001234 -9223372036854775808 18446744073709551615 4 -7 %"
ARGS = ["-ab13", "--"]


def run(work):
    auto = ROOT / "ports/aur/auto"
    elf = work / "aur_libc.elf"
    args = Namespace(sources=[Path(__file__).with_suffix(".c"), auto / "libc.c"],
                     output=elf, I=[], D=[], retain=[], Werror=True, freestanding=False)
    cc.build(args, work, profile=auto / "include", wrap_main=True)
    elf.chmod(0o755)
    (work / "probe").write_bytes(b"XOS!")
    (work / "scan").write_bytes(b"X  4fT 21 z")
    cmd = ["wsl.exe", "-d", "Ubuntu", "--cd", work, "--exec"] if os.name == "nt" else []
    result = subprocess.run([*cmd, "env", "-i", "LANG=C", "./" + elf.name, *ARGS, "probe", "scan"],
                            cwd=work, capture_output=True, timeout=30)
    if result.returncode or result.stdout != (EXPECTED + "\n").encode():
        raise AssertionError(result)
    print("AUR LIBC LINUX PASS")

    from boot_i386 import IMAGE, boot
    from uart_elf import cases, packets, transfer
    cases.append(("write /ram/probe XOS!", "OK"))
    cases.append(("write /ram/scan X  4fT 21 z", "OK"))
    transfer(elf.read_bytes(), f"ELF OK\r\n{EXPECTED}\r\nExit 0", " " + " ".join(ARGS) + " /ram/probe /ram/scan")
    boot(IMAGE.read_bytes(), tuple(cases), packets)
    print("AUR LIBC XILIANOS PASS")


if __name__ == "__main__":
    cc.BUILD.mkdir(exist_ok=True)
    with TemporaryDirectory(prefix="obj_aur_libc_", dir=cc.BUILD) as tmp:
        run(Path(tmp))
