# SPDX-License-Identifier: GPL-3.0-only
"""Exercise real i386 execve on Linux or an emulated XilianOS kernel."""
import argparse
from hashlib import sha256
from pathlib import Path
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT / "build"


def artifact(name):
    data = (BUILD / name).read_bytes()
    print(name, len(data), sha256(data).hexdigest())
    return data


def linux():
    binary = artifact("EXEC.ELF")
    with tempfile.TemporaryDirectory(prefix="xos-exec-") as directory:
        root = Path(directory).resolve()
        for filename in ("parent", "child"):
            path = root / filename
            path.write_bytes(binary)
            path.chmod(0o755)
        for _ in range(2):
            result = subprocess.run([root / "parent", root, "linux"], cwd=root,
                                    capture_output=True, timeout=10, stdin=subprocess.DEVNULL)
            if (result.returncode, result.stdout, result.stderr) != (0, b"i386 execve OK\n", b""):
                raise AssertionError(result)
            if set(root.iterdir()) != {root / "parent", root / "child"}:
                raise AssertionError("Scratch files remained after execve")
    print("XILIANOS LINUX EXECVE REFERENCE PASS")


def guest(kernel, legacy, packages):
    from boot_i386 import boot
    from uart_elf import cases, packets, transfer
    probe = artifact("EXEC.ELF")
    launch = artifact("REPLACE.ELF")
    trace = []
    replacements = []

    def send(data, words, output, status=0):
        if len(words) + 12 > 63:
            raise AssertionError("Oversized UART command")
        transfer(data, f"ELF OK\r\n{output}\r\nExit {status}", " " + words if words else "")

    def replace(data, words, output, status=0):
        replacements.append((len(cases), status))
        send(data, words, output, status)

    if legacy:
        replace(probe, "/ram", "i386 execve ENOSYS", 77)
        replace(launch, "/ram/missing", "exec: syscall unavailable", 126)
    else:
        init = artifact("EXECINIT.ELF")
        if init.count(probe) != 1:
            raise AssertionError("Rebuild EXECINIT.ELF with the current EXEC.ELF")
        send(init, "", "exec target ready")
        for _ in range(2):
            replace(probe, "/ram", "i386 execve OK")
            cases.append(("ls /ram/.xos-exec", "Not found"))
        cases.append(("rm /ram/child", "OK"))
        send(init, "-l", "exec target ready")
        replace(probe, "-l", "i386 execve empty OK")
        cases.append(("rm /ram/child", "OK"))
        replace(launch, "/ram/missing", "exec: not found", 127)
        replace(launch, "/ram", "exec: cannot execute", 126)
        if packages:
            send(artifact("pacman_bootstrap.elf"), "", "pacman 3.5.4-1 staged in RAMFS")
            send(artifact("pm_grepcidr.elf"), "put", "Saved /ram/local.pkg.tar")
            pm = "/ram/bin/pacman"
            replace(launch, pm+" -U --noconfirm /ram/local.pkg.tar", "installed grepcidr 2.0-1")
            replace(launch, pm+" -Qkk grepcidr", "grepcidr: 1 total file, 0 altered files")
            cases.append(("write /ram/ip 192.0.2.7", "OK"))
            replace(launch, "/ram/bin/grepcidr -c 192.0.2.7 /ram/ip", "1")
            replace(launch, "/ram/bin/grepcidr -c 192.0.2.8 /ram/ip", "0", 1)
            replace(launch, pm+" -R --noconfirm grepcidr", "removed grepcidr 2.0-1")
            cases.append(("pacman -Q", "pacman 3.5.4-1\r\nExit 0"))
    cases.append(("linux :abi", "i386 stack envp auxv regs errno OK\r\nExit 37"))
    print(kernel.name, sha256(kernel.read_bytes()).hexdigest())
    boot(kernel.read_bytes(), tuple(cases), packets, syscalls=trace)
    for index, status in replacements:
        calls = [(nr, a) for i, nr, a, _ in trace if i == index]
        exits = [a for nr, a in calls if nr in (1, 252)]
        if not any(nr == 11 for nr, _ in calls) or exits != [status]:
            raise AssertionError((index, calls))
    print("XILIANOS EXECVE I386 PASS")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("kernel", type=Path, nargs="?", default=BUILD / "XilianOS.bin")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--linux", action="store_true", help="run a real Linux i386 reference under WSL")
    mode.add_argument("--legacy", action="store_true", help="expect ENOSYS")
    mode.add_argument("--packages", action="store_true", help="also exec pacman and its installed filter")
    args = parser.parse_args()
    if args.linux:
        linux()
    else:
        guest(args.kernel, args.legacy, args.packages)
