# SPDX-License-Identifier: GPL-3.0-only
"""Check Linux i386 descriptor readiness in XilianOS and under Linux."""
import argparse
from pathlib import Path
import subprocess
import tempfile

from linux_exec import artifact, BUILD


def linux():
    with tempfile.TemporaryDirectory(prefix="xos-poll-") as name:
        probe = Path(name) / "probe"
        probe.write_bytes(artifact("POLL.ELF"))
        probe.chmod(0o755)
        result = subprocess.run([probe, "-h"], timeout=10, stdin=subprocess.DEVNULL,
                                capture_output=True)
        if (result.returncode, result.stdout, result.stderr) != (0, b"i386 poll OK\n", b""):
            raise AssertionError(result)
    print("XILIANOS LINUX POLL REFERENCE PASS")


def guest(kernel, legacy):
    from boot_i386 import boot
    from uart_elf import cases, packets, transfer
    probe = artifact("POLL.ELF")
    calls = []
    if legacy:
        transfer(probe, "ELF OK\r\ni386 poll ENOSYS\r\nExit 77")
    else:
        for args, label in [("", ""), (" -e", "errors "), (" -t", "time "), ("", "")]:
            transfer(probe, "ELF OK\r\ni386 poll " + label + "OK\r\nExit 0", args)
    cases.append(("linux :abi", "i386 stack envp auxv regs errno OK\r\nExit 37"))
    boot(kernel.read_bytes(), tuple(cases), packets, syscalls=calls)
    if not legacy:
        for index in (0, 3):
            exits = [a for i, nr, a, _ in calls if i == index and nr == 1]
            if exits != [51, 52, 53, 54, 0]:
                raise AssertionError(exits)
        required = {82, 142, 168, 308, 309, 413, 414}
        missing = required - {nr for i, nr, _, _ in calls if i < 4}
        if missing:
            raise AssertionError(missing)
    print("XILIANOS POLL I386 PASS")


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
