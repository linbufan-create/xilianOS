# SPDX-License-Identifier: GPL-3.0-only
"""Run the same static i386 pipe test on Linux and in the XilianOS guest."""
import argparse
from pathlib import Path
import subprocess
import tempfile

from linux_exec import artifact, BUILD


def linux():
    with tempfile.TemporaryDirectory(prefix="xos-pipe-") as name:
        root = Path(name)
        for file, app in [("PIPE.ELF", "probe"), ("PIPELINE.ELF", "run"),
                          ("makepkg_ddate.elf", "ddate"), ("makepkg_minised.elf", "minised")]:
            path = root / app
            path.write_bytes(artifact(file))
            path.chmod(0o755)
        for cmd, rc, reply, error in [
                ("probe -h", 0, "i386 pipe OK", ""),
                ("run ddate 1 1 2026 | minised s/Chaos/XOS/", 0, "Sweetmorn, XOS 1, 3192 YOLD", ""),
                ("run absent | minised p", 127, "", "pipeline: cannot execute"),
                ("run ddate 1 1 2026 | absent", 127, "", "pipeline: cannot execute")]:
            result = subprocess.run(("./" + cmd).split(), cwd=root, timeout=8, capture_output=True)
            def encoded(line):
                return (line + "\n").encode() if line else b""
            if (result.returncode, result.stdout, result.stderr) != (rc, encoded(reply), encoded(error)):
                raise AssertionError(result)
    print("XILIANOS LINUX PIPE REFERENCE PASS")


def guest(kernel, legacy, packages, csvquote, fex, bgrep):
    from boot_i386 import boot
    from uart_elf import cases, packets, transfer
    calls, runs = [], []
    probe = artifact("PIPE.ELF")
    runner = artifact("PIPELINE.ELF")

    def send(data, words, reply, status=0):
        if len("linux :uart" + words) > 63:
            raise AssertionError(words)
        transfer(data, "ELF OK\r\n" + reply + f"\r\nExit {status}", words)

    if legacy:
        send(probe, "", "i386 pipe ENOSYS", 77)
        send(runner, " a | b", "pipeline: pipe failed", 125)
    else:
        for _ in range(2):
            send(probe, "", "i386 pipe OK")
        send(runner, " a | b | c", "pipeline: only two programs supported", 2)
        send(runner, " /ram/absent | b", "pipeline: cannot execute", 127)
        if packages:
            send(artifact("pacman_bootstrap.elf"), "", "pacman 3.5.4-1 staged in RAMFS")
            for name, version in [("minised", "1.16-2"), ("ddate", "0.2.2-3")]:
                send(artifact("pm_" + name + ".elf"), " put", "Saved /ram/local.pkg.tar")
                cases.extend([("pacman -U --noconfirm /ram/local.pkg.tar",
                               f"installed {name} {version}\r\nExit 0"),
                              ("rm /ram/local.pkg.tar", "OK")])
            cases.append(("cd /ram/bin", "OK"))
            for cmd, output in [("ddate 1 1 2026 | minised s/Chaos/XOS/", "Sweetmorn, XOS 1, 3192 YOLD"),
                                ("pacman -Q minised | minised s/minised/XOS/", "XOS 1.16-2")]:
                runs.append(len(cases))
                send(runner, " " + cmd, output)
            if bgrep:
                send(artifact("pm_bgrep.elf"), " put", "Saved /ram/local.pkg.tar")
                cases.extend([("pacman -U --noconfirm /ram/local.pkg.tar",
                               "installed bgrep 1.0-1\r\nExit 0"),
                              ("rm /ram/local.pkg.tar", "OK")])
                for cmd, result in [("pacman -Q bgrep | bgrep -b 312e30", "00000006"),
                                    ("pacman -Q bgrep | bgrep -c 6267726570", "1")]:
                    runs.append(len(cases))
                    send(runner, " " + cmd, result)
                cases.append(("pacman -R --noconfirm bgrep", "removed bgrep 1.0-1\r\nExit 0"))
            if fex:
                send(artifact("pm_fex.elf"), " put", "Saved /ram/local.pkg.tar")
                cases.extend([("pacman -U --noconfirm /ram/local.pkg.tar",
                               "installed fex 2.0.0-1\r\nExit 0"),
                              ("rm /ram/local.pkg.tar", "OK")])
                for cmd, result in [("pacman -Q fex | fex 2", "2.0.0-1"),
                                    ("ddate 1 1 2026 | fex 2", "Chaos")]:
                    runs.append(len(cases))
                    send(runner, " " + cmd, result)
                cases.append(("pacman -R --noconfirm fex", "removed fex 2.0.0-1\r\nExit 0"))
            send(runner, " ddate 1 1 2026 | absent", "pipeline: cannot execute", 127)
            cases.append(("cd /ram", "OK"))
            cases.append(("pacman -R --noconfirm ddate minised",
                          "removed ddate 0.2.2-3\r\nremoved minised 1.16-2\r\nExit 0"))
            if csvquote:
                send(artifact("pm_csvquote.elf"), " put", "Saved /ram/local.pkg.tar")
                cases.extend([("pacman -U --noconfirm /ram/local.pkg.tar",
                               "installed csvquote 0.r52.baf37fa-1\r\nExit 0"),
                              ("rm /ram/local.pkg.tar", "OK"),
                              ("write /ram/csv 1,Qa,bQ", "OK"), ("cd /ram/bin", "OK")])
                runs.append(len(cases))
                send(runner, " csvquote -q Q /ram/csv | csvquote -u", "1,Qa,bQ")
                cases.extend([("cd /ram", "OK"), ("cat /ram/csv", "1,Qa,bQ"),
                              ("pacman -R --noconfirm csvquote",
                               "removed csvquote 0.r52.baf37fa-1\r\nExit 0")])
            cases.append(("pacman -Q", "pacman 3.5.4-1\r\nExit 0"))
    cases.append(("linux :abi", "i386 stack envp auxv regs errno OK\r\nExit 37"))
    boot(kernel.read_bytes(), tuple(cases), packets, syscalls=calls)
    for index in runs:
        seq = [(nr, fd) for i, nr, fd, _ in calls if i == index]
        dispatch = [nr for nr, _ in seq if nr in (2, 7, 11, 63, 331)]
        if dispatch != [331, 2, 63, 11, 63, 7, 11]:
            raise AssertionError(dispatch)
        pivot = seq.index((63, 3))
        if ((4, 1) not in seq[:pivot] or (3, 0) not in seq[pivot:] or
                (4, 1) not in seq[pivot:]):
            raise AssertionError(seq)
    print("XILIANOS PIPE I386 PASS")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("kernel", type=Path, nargs="?", default=BUILD / "XilianOS.bin")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--linux", action="store_true")
    mode.add_argument("--legacy", action="store_true")
    mode.add_argument("--packages", action="store_true")
    parser.add_argument("--csvquote", action="store_true", help="include a CSV pipeline with --packages")
    parser.add_argument("--bgrep", action="store_true", help="scan pacman output for bytes")
    parser.add_argument("--fex", action="store_true", help="pipe pacman and ddate into the field extractor")
    opts = parser.parse_args()
    if opts.bgrep and not opts.packages:
        parser.error("--bgrep requires --packages")
    if opts.fex and not opts.packages:
        parser.error("--fex requires --packages")
    if opts.csvquote and not opts.packages:
        parser.error("--csvquote requires --packages")
    if opts.linux:
        linux()
    else:
        guest(opts.kernel, opts.legacy, opts.packages, opts.csvquote, opts.fex, opts.bgrep)
