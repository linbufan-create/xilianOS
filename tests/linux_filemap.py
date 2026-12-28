# SPDX-License-Identifier: GPL-3.0-only
"""Cross-check one static i386 ELF on Linux, RAMFS and the FAT32 fixture."""
import argparse
from pathlib import Path
import subprocess
import tempfile

from linux_exec import artifact, BUILD


def linux():
    with tempfile.TemporaryDirectory(prefix="xos-map-") as work:
        root = Path(work)
        program = root / "probe"
        program.write_bytes(artifact("FILEMAP.ELF"))
        program.chmod(0o755)
        for args, output in [(("-h",), b"i386 filemap OK\n"),
                             (("-p", "probe"), b"i386 mapped ELF OK\n")]:
            p = subprocess.run([program, *args], cwd=root, stdin=subprocess.DEVNULL,
                               capture_output=True, timeout=15)
            if (p.returncode, p.stdout, p.stderr) != (0, output, b"") or (root / ".filemap").exists():
                raise AssertionError(p)
    print("XILIANOS FILEMAP LINUX REFERENCE PASS")


def guest(kernel, legacy, fat, package):
    from boot_i386 import boot
    from uart_elf import cases, packets, transfer
    probe = artifact("FILEMAP.ELF")
    calls = []
    if fat:
        transfer(probe, "ELF OK\r\ni386 filemap FAT OK\r\nExit 0", " -f")
        cases.append(("cat /sd/message.txt", "A" * 511 + "\r\nxos> ?hello"))
    else:
        cases.append(("cd /ram", "OK"))
        expected = "unavailable\r\nExit 77" if legacy else "OK\r\nExit 0"
        for _ in range(2):
            transfer(probe, "ELF OK\r\ni386 filemap " + expected)
            cases.append(("ls /ram/.filemap", "Not found"))
        if package:
            transfer(artifact("pacman_bootstrap.elf"), "ELF OK\r\npacman 3.5.4-1 staged in RAMFS\r\nExit 0")
            transfer(artifact("pm_qprint.elf"), "ELF OK\r\nSaved /ram/local.pkg.tar\r\nExit 0", " put")
            cases.extend([("pacman -U --noconfirm /ram/local.pkg.tar",
                           "installed qprint 1.1-1\r\nExit 0"), ("rm /ram/local.pkg.tar", "OK")])
            mapped = len(cases)
            transfer(probe, "ELF OK\r\ni386 mapped ELF OK\r\nExit 0", " -p /ram/bin/qprint")
            cases.extend([("write /ram/qp X=69lian=21", "OK"),
                          ("linux /ram/bin/qprint -d /ram/qp", "Xilian!\r\nExit 0"),
                          ("pacman -Qkk qprint", "qprint: 1 total file, 0 altered files\r\nExit 0"),
                          ("pacman -R --noconfirm qprint", "removed qprint 1.1-1\r\nExit 0")])
    cases.append(("linux :abi", "i386 stack envp auxv regs errno OK\r\nExit 37"))
    boot(kernel.read_bytes(), tuple(cases), packets, syscalls=calls)
    if not legacy and not fat:
        for i in (1, 3):
            nr = [n for j, n, _, _ in calls if j == i]
            exits = [a for j, n, a, _ in calls if j == i and n == 1]
            if not {2, 7, 41, 90, 91, 192}.issubset(nr) or exits != [63, 0]:
                raise AssertionError((nr, exits))
        if package and [n for i, n, _, _ in calls if i == mapped and n in (91, 192)] != [192, 91]:
            raise AssertionError("Expected the installed ELF to be mapped then unmapped")
    print("XILIANOS I386 FILEMAP PASS")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("kernel", nargs="?", type=Path)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--linux", action="store_true")
    mode.add_argument("--legacy", action="store_true")
    mode.add_argument("--fat", action="store_true")
    mode.add_argument("--package", action="store_true")
    opts = parser.parse_args()
    if opts.linux:
        linux()
    else:
        image = opts.kernel or BUILD / ("fixture.bin" if opts.fat else "XilianOS.bin")
        guest(image, opts.legacy, opts.fat, opts.package)
