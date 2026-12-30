# SPDX-License-Identifier: GPL-3.0-only
"""Cross-check native AUR descriptor, positioned I/O and mapping wrappers."""
from argparse import Namespace
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import xos_cc as cc


def run(work):
    auto = ROOT / "ports/aur/auto"
    elf = work / "aur_posix.elf"
    args = Namespace(sources=[Path(__file__).with_suffix(".c"), auto / "libc.c", auto / "posix.c"],
                     output=elf, I=[], D=[], retain=[], Werror=True, freestanding=False)
    cc.build(args, work, profile=auto / "include", wrap_main=True)
    elf.chmod(0o755)
    cmd = ["wsl.exe", "-d", "Ubuntu", "--cd", work, "--exec"] if os.name == "nt" else []
    result = subprocess.run([*cmd, "./" + elf.name, "sample"], cwd=work, capture_output=True, timeout=30)
    if result.returncode or result.stdout != b"AUR POSIX OK\n" or (work / "sample").exists():
        raise AssertionError(result)
    print("AUR POSIX LINUX PASS")

    from boot_i386 import IMAGE, boot
    from uart_elf import cases, packets, transfer
    transfer(elf.read_bytes(), "ELF OK\r\nAUR POSIX OK\r\nExit 0", " /ram/sample")
    cases.append(("cat /ram/sample", "Not found"))
    boot(IMAGE.read_bytes(), tuple(cases), packets)
    print("AUR POSIX XILIANOS PASS")


if __name__ == "__main__":
    cc.BUILD.mkdir(exist_ok=True)
    with TemporaryDirectory(prefix="obj_aur_posix_", dir=cc.BUILD) as tmp:
        run(Path(tmp))
