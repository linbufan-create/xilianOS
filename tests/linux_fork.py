# SPDX-License-Identifier: GPL-3.0-only
"""Run an i386 fork/wait reference and check complete guest syscall traces."""
import argparse
from pathlib import Path
import subprocess
import tempfile

from linux_exec import artifact, BUILD


def linux():
    with tempfile.TemporaryDirectory(prefix="xos-fork-") as name:
        root = Path(name)
        for program in ("FORK.ELF", "SPAWN.ELF"):
            path = root / program
            path.write_bytes(artifact(program))
            path.chmod(0o755)
        for cmd, status, output, error in [
                (["./FORK.ELF", "-h"], 0, b"i386 fork wait OK\n", b""),
                (["./SPAWN.ELF", "./FORK.ELF", "-h"], 0, b"i386 fork wait OK\nchild exit 0\n", b""),
                (["./SPAWN.ELF", "./absent"], 127, b"child exit 127\n", b"spawn: cannot execute\n")]:
            result = subprocess.run(cmd, capture_output=True, timeout=8, cwd=root)
            if (result.returncode, result.stdout, result.stderr) != (status, output, error):
                raise AssertionError(result)
            if (root / ".fork-data").exists():
                raise AssertionError("Leftover guest scratch file")
    print("XILIANOS LINUX FORK REFERENCE PASS")


def guest(kernel, legacy, packages):
    from boot_i386 import boot
    from uart_elf import cases, packets, transfer
    probe = artifact("FORK.ELF")
    runner = artifact("SPAWN.ELF")
    calls = []
    check = {}

    def send(binary, args, answer, rc, kind=None):
        if kind:
            check[len(cases)] = (kind, rc)
        transfer(binary, "ELF OK\r\n" + answer.replace("\n", "\r\n") + f"\r\nExit {rc}", args)

    if legacy:
        send(probe, "", "i386 fork ENOSYS", 77)
        send(runner, " /ram/missing", "spawn: fork failed", 125)
    else:
        for _ in range(2):
            send(probe, "", "i386 fork wait OK", 0, "probe")
            cases.append(("ls /ram/.fork-data", "Not found"))
        send(runner, " /ram/missing", "spawn: cannot execute\nchild exit 127", 127, "exec")
        if packages:
            # The child execs twice before exit. The larger image has to
            # stage above the snapshot and refuses a live high page first.
            init = artifact("EXECINIT.ELF")
            if init.count(artifact("EXEC.ELF")) != 1:
                raise AssertionError("Stale EXECINIT.ELF")
            for flag, arg, text in [("", "/ram", "i386 execve OK"),
                                    (" -l", "-l", "i386 execve empty OK")]:
                send(init, flag, "exec target ready", 0)
                send(runner, " /ram/child " + arg, text + "\nchild exit 0", 0, "chain")
                cases.append(("rm /ram/child", "OK"))
            send(artifact("pacman_bootstrap.elf"), "", "pacman 3.5.4-1 staged in RAMFS", 0)
            send(artifact("pm_ddate.elf"), " put", "Saved /ram/local.pkg.tar", 0)
            for args, reply, rc in [
                    ("pacman -U --noconfirm /ram/local.pkg.tar", "installed ddate 0.2.2-3", 0),
                    ("pacman -Qkk ddate", "ddate: 1 total file, 0 altered files", 0),
                    ("ddate 29 2 2024", "St. Tib's Day, 3190 YOLD", 0),
                    ("ddate 29 2 2023", "Invalid date -- out of range", 255),
                    ("pacman -R --noconfirm ddate", "removed ddate 0.2.2-3", 0)]:
                send(runner, " /ram/bin/" + args, reply + f"\nchild exit {rc}", rc, "exec")
            cases.append(("pacman -Q", "pacman 3.5.4-1\r\nExit 0"))
    cases.append(("linux :abi", "i386 stack envp auxv regs errno OK\r\nExit 37"))
    boot(kernel.read_bytes(), tuple(cases), packets, syscalls=calls)
    for index, (kind, rc) in check.items():
        seq = [(nr, a) for i, nr, a, _ in calls if i == index]
        exits = [a & 255 for nr, a in seq if nr in (1, 252)]
        if kind == "exec":
            order = [nr for nr, _ in seq if nr in (1, 2, 7, 11, 114, 252)]
            if exits != [rc, rc] or order not in ([2, 11, 1, 7, 1], [2, 11, 252, 7, 1]):
                raise AssertionError((index, seq))
        elif kind == "chain":
            nrs = [nr for nr, _ in seq]
            if (exits != [0, 0] or nrs[:2] != [2, 11] or nrs.count(11) < 3
                    or nrs[-1] != 1 or nrs.index(7) < nrs.index(1)):
                raise AssertionError((index, seq))
        elif exits != [35, 42, 0] or sum(nr == 2 for nr, _ in seq) != 5:
            raise AssertionError((index, seq))
    print("XILIANOS FORK I386 PASS")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("kernel", type=Path, nargs="?", default=BUILD / "XilianOS.bin")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--linux", action="store_true")
    mode.add_argument("--legacy", action="store_true")
    mode.add_argument("--packages", action="store_true")
    opts = parser.parse_args()
    if opts.linux:
        linux()
    else:
        guest(opts.kernel, opts.legacy, opts.packages)
