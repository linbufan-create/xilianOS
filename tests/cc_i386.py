# SPDX-License-Identifier: GPL-3.0-only
"""Run the two-source C program from scripts/xos_cc.py on Linux and XilianOS."""
import argparse
from pathlib import Path
import subprocess
import tempfile

from linux_exec import artifact, BUILD


# Use the same argument vectors for both kernels. Include punctuation whose
# low five bits would look like a vowel without the ASCII letter range check.
USAGE = "usage: words TEXT"
SAMPLES = [
    (("XilianOS",), "XilianOS: 8 bytes, 4 vowels", 0),
    (("Tang Nano",), "Tang Nano: 9 bytes, 3 vowels", 0),
    ((), USAGE, 2),
    (("Tang", "Nano"), USAGE, 2),
    (("AEiou!09",), "AEiou!09: 8 bytes, 5 vowels", 0),
    (("xyz",), "xyz: 3 bytes, 0 vowels", 0),
]


def linux(program):
    with tempfile.TemporaryDirectory(prefix="xos-cc-") as work:
        path = Path(work) / "words"
        path.write_bytes(program)
        path.chmod(0o755)
        # Linux can also supply operands longer than the UART command line.
        limits = [(("a" * 63,), "a" * 63 + ": 63 bytes, 63 vowels", 0),
                  (("a" * 64,), USAGE, 2)]
        for args, text, status in SAMPLES + limits:
            run = subprocess.run([path, *args], cwd=work, stdin=subprocess.DEVNULL,
                                 capture_output=True, timeout=10)
            if (run.returncode, run.stdout, run.stderr) != (status, (text + "\n").encode("ascii"), b""):
                raise AssertionError(run)
    print("XILIANOS CC LINUX REFERENCE PASS")


def guest(program, kernel):
    from boot_i386 import boot
    from uart_elf import cases, packets, transfer
    calls = []
    for args, text, status in SAMPLES:
        words = "".join(f' "{arg}"' if " " in arg else " " + arg for arg in args)
        transfer(program, f"ELF OK\r\n{text}\r\nExit {status}", words)
    cases.append(("linux :abi", "i386 stack envp auxv regs errno OK\r\nExit 37"))
    boot(kernel.read_bytes(), tuple(cases), packets, syscalls=calls)
    for index, (args, _, status) in enumerate(SAMPLES):
        events = [(nr, fd) for i, nr, fd, _ in calls if i == index]
        if (4, 1) not in events or events[-1] not in ((1, status), (252, status)):
            raise AssertionError((args, events))
    print("XILIANOS CC I386 PASS")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("kernel", type=Path, nargs="?", default=BUILD / "XilianOS.bin")
    parser.add_argument("--linux", action="store_true")
    opts = parser.parse_args()
    program = artifact("CC.ELF")
    if opts.linux:
        linux(program)
    else:
        guest(program, opts.kernel)
