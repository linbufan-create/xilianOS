# SPDX-License-Identifier: GPL-3.0-only
"""Cross-check mremap and MAP_FIXED_NOREPLACE with one static i386 ELF."""
import argparse
from pathlib import Path
import subprocess
import tempfile

from linux_exec import artifact, BUILD


def linux():
    with tempfile.TemporaryDirectory(prefix="xos-remap-") as work:
        root = Path(work)
        program = root / "probe"
        program.write_bytes(artifact("REMAP.ELF"))
        program.chmod(0o755)
        p = subprocess.run([program, "-h"], cwd=root, stdin=subprocess.DEVNULL,
                           capture_output=True, timeout=15)
        if (p.returncode, p.stdout, p.stderr) != (0, b"i386 remap OK\n", b"") or (root / ".remap").exists():
            raise AssertionError(p)
    print("XILIANOS REMAP LINUX REFERENCE PASS")


def guest(kernel, legacy):
    from boot_i386 import boot
    from uart_elf import cases, packets, transfer
    probe = artifact("REMAP.ELF")
    calls = []
    cases.append(("cd /ram", "OK"))
    expected = "unavailable\r\nExit 77" if legacy else "OK\r\nExit 0"
    for _ in range(2):
        transfer(probe, "ELF OK\r\ni386 remap " + expected)
        cases.append(("ls /ram/.remap", "Not found"))
    cases.append(("linux :abi", "i386 stack envp auxv regs errno OK\r\nExit 37"))
    boot(kernel.read_bytes(), tuple(cases), packets, syscalls=calls)
    required = {163, 192} if legacy else {2, 5, 7, 10, 90, 91, 163, 192}
    for i in (1, 3):
        numbers = [nr for j, nr, _, _ in calls if j == i]
        exits = [a for j, nr, a, _ in calls if j == i and nr == 1]
        if not required.issubset(numbers) or exits != ([77] if legacy else [64, 0]):
            raise AssertionError((numbers, exits))
    print("XILIANOS I386 REMAP PASS")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("kernel", type=Path, nargs="?", default=BUILD / "XilianOS.bin")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--linux", action="store_true")
    mode.add_argument("--legacy", action="store_true")
    opts = parser.parse_args()
    if opts.linux:
        linux()
    else:
        guest(opts.kernel, opts.legacy)
