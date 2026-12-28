# SPDX-License-Identifier: GPL-3.0-only
"""Exercise live wait, yield and streams larger than a single pipe ring."""
import argparse
from pathlib import Path
import subprocess
import tempfile

from linux_exec import artifact, BUILD


def linux():
    with tempfile.TemporaryDirectory(prefix="xos-coop-") as name:
        root = Path(name)
        for file, app in [("COOP.ELF", "probe"), ("PIPELINE.ELF", "run"),
                          ("makepkg_cat.elf", "cat"), ("makepkg_minised.elf", "minised")]:
            path = root / app
            path.write_bytes(artifact(file))
            path.chmod(0o755)
        (root / "rows").write_bytes(b"red-red\n" * 625)
        for cmd, reply in [("probe -h", b"i386 coop OK\n"),
                           ("run -s cat rows | minised -n 600p", b"red-red\n")]:
            result = subprocess.run(("./" + cmd).split(), cwd=root, timeout=10,
                                    stdin=subprocess.DEVNULL, capture_output=True)
            if (result.returncode, result.stdout, result.stderr) != (0, reply, b""):
                raise AssertionError(result)
    print("XILIANOS LINUX COOPERATIVE REFERENCE PASS")


def guest(kernel, legacy):
    from boot_i386 import boot
    from uart_elf import cases, packets, transfer
    calls = []

    def send(file, words, reply, status=0):
        if len("linux :uart" + words) > 63:
            raise AssertionError(words)
        index = len(cases)
        transfer(artifact(file), "ELF OK\r\n" + reply + f"\r\nExit {status}", words)
        return index

    if legacy:
        send("COOP.ELF", "", "i386 coop ENOSYS", 77)
        old = send("PIPELINE.ELF", " -s a | b", "pipeline: streaming unavailable", 125)
    else:
        probe = send("COOP.ELF", "", "i386 coop OK")
        send("COOP.ELF", " -e", "i386 coop retry OK")
        send("COOP.ELF", " -f", "i386 rows ready")
        send("pacman_bootstrap.elf", "", "pacman 3.5.4-1 staged in RAMFS")
        for name in ("xostext 1.0-1", "minised 1.16-2"):
            send("pm_" + name.split()[0] + ".elf", " put", "Saved /ram/local.pkg.tar")
            cases.extend([("pacman -U --noconfirm /ram/local.pkg.tar", f"installed {name}\r\nExit 0"),
                          ("rm /ram/local.pkg.tar", "OK")])
        cases.append(("cd /ram/bin", "OK"))
        # Both early exits abandon a suspended producer. A fresh pipe and
        # re-open of the same file must succeed, with no leaked VFS slots.
        for _ in range(3):
            send("PIPELINE.ELF", " -s cat /ram/rows | absent", "pipeline: cannot execute", 127)
            send("PIPELINE.ELF", " -s cat /ram/rows | minised 1q", "red-red")
        stream = send("PIPELINE.ELF", " -s cat /ram/rows | minised -n 600p", "red-red")
        cases.extend([("cd /ram", "OK"), ("rm /ram/rows", "OK"),
                      ("pacman -R --noconfirm minised", "removed minised 1.16-2\r\nExit 0"),
                      ("pacman -R --noconfirm xostext", "removed xostext 1.0-1\r\nExit 0"),
                      ("pacman -Q", "pacman 3.5.4-1\r\nExit 0")])
        send("COOP.ELF", "", "i386 coop OK")
    cases.append(("linux :abi", "i386 stack envp auxv regs errno OK\r\nExit 37"))
    boot(kernel.read_bytes(), tuple(cases), packets, syscalls=calls)
    if legacy:
        if any(i == old and nr in (2, 11, 331) for i, nr, _, _ in calls):
            raise AssertionError("old kernel started a streaming pipeline")
    else:
        exits = [a for i, nr, a, _ in calls if i == probe and nr == 1]
        if exits != [23, 33, 32, 0]:
            raise AssertionError(exits)
        seq = [(nr, a) for i, nr, a, _ in calls if i == stream]
        if [nr for nr, _ in seq if nr in (2, 7, 11, 63, 331)] != [331, 2, 63, 11, 63, 11]:
            raise AssertionError(seq)
        # 8 full 512-byte writes, the ninth stalls, and cat's final
        # write must occur after the consumer has started reading.
        pivot = seq.index((3, 0))
        if seq[:pivot].count((4, 1)) != 9 or (4, 1) not in seq[pivot:seq.index((1, 0))]:
            raise AssertionError(seq)
    print("XILIANOS COOPERATIVE I386 PASS")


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
