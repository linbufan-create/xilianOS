# SPDX-License-Identifier: GPL-3.0-only
"""Exercise pacman -D on actual i386 kernel code, including older kernels."""
import argparse
from pathlib import Path

from boot_i386 import IMAGE, boot
from uart_elf import cases, packets, transfer


def command(line, reply):
    if len(line) > 63:
        raise AssertionError(line)
    cases.append((line, reply.replace("\n", "\r\n")))


def send(image, args, reply):
    if len("linux :uart " + args) > 63:
        raise AssertionError(args)
    transfer(image, "ELF OK\r\n" + reply.replace("\n", "\r\n"), " " + args if args else "")


parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("kernel", type=Path)
parser.add_argument("--legacy", action="store_true", help="require rejection on a kernel without rename")
args = parser.parse_args()
pm = IMAGE.with_name("pacman.elf").read_bytes()
carrier = IMAGE.with_name("pm_deliver.elf").read_bytes()
bootstrap = IMAGE.with_name("pacman_bootstrap.elf").read_bytes()
if bootstrap.count(pm) != 1:
    raise AssertionError("Rebuild pacman_bootstrap.elf")
token = "160ba533"
base = "/ram/t" + token
record = base + "/db/local/machine-1.0-1"
auto = f"-Dr{base} --asdeps --noconfirm machine"
manual = f"-Dr{base} --asexplicit --noconfirm machine"
explicit = "machine: install reason has been set to 'explicitly installed'\nExit 0"
dependency = "machine: install reason has been set to 'installed as dependency'\nExit 0"
send(bootstrap, "", "pacman 3.5.4-1 staged in RAMFS\nExit 0")
send(carrier, "init " + token, "Archive ready\nExit 0")
send(pm, f"-U --noconfirm -r {base} {base}/a", "installed machine 1.0-1\nExit 0")
send(pm, manual, explicit)
command(f"write {record}/.reason held", "OK")
send(pm, auto, "error: could not set install reason for package machine (could not open database)\nExit 1")
command(f"cat {record}/.reason", "held")
command(f"rm {record}/.reason", "OK")
command(f"ls {base}/db/db.lck", "Not found")
command(f"pacman -Qeq -r {base}", "machine\nExit 0")
if args.legacy:
    send(pm, auto, "error: kernel lacks rename for database updates\n"
         "error: could not set install reason for package machine (could not update database)\nExit 1")
    command(f"pacman -Qdtq -r {base}", "Exit 1")
else:
    # Emulator only. With 18 of 64 nodes used, leave exactly one free
    # for db.lck. A no-op fits, but creating .reason must fail.
    for i in range(45):
        command(f"mkdir /ram/fill{i}", "OK")
    send(pm, manual, explicit)
    send(pm, auto, "error: could not set install reason for package machine (could not update database)\nExit 1")
    command(f"ls {base}/db/db.lck", "Not found")
    command(f"ls {record}/.reason", "Not found")
    command(f"pacman -Qeq -r {base}", "machine\nExit 0")
    command(f"pacman -Qqkk -r {base}", "Exit 0")
    # One extra slot suffices for both the stage and atomic replacement.
    command("rmdir /ram/fill44", "OK")
    send(pm, auto, dependency)
    for i in range(44):
        command(f"rmdir /ram/fill{i}", "OK")
    command(f"pacman -Qdtq -r {base}", "machine\nExit 0")
    command(f"pacman -Qe -r {base}", "Exit 1")
    command(f"pacman -Qqkk -r {base}", "Exit 0")
    send(pm, auto, dependency)
    send(pm, manual, explicit)
command(f"ls {base}/db/db.lck", "Not found")
command(f"ls {record}/.reason", "Not found")
command(f"pacman -Qeq -r {base}", "machine\nExit 0")
command(f"pacman -Qqkk -r {base}", "Exit 0")
send(carrier, "check " + token, "Payload verified\nExit 0")
command(f"linux {base}/bin/machine -m", "i386\nExit 0")
send(pm, f"-R --noconfirm -r {base} machine", "removed machine 1.0-1\nExit 0")
send(carrier, "clean " + token, "Fixture removed\nExit 0")
command(f"ls {base}", "Not found")
boot(args.kernel.read_bytes(), tuple(cases), packets)
print("XILIANOS PACMAN DATABASE LEGACY REJECTION PASS" if args.legacy else
      "XILIANOS PACMAN DATABASE RENAME PASS")
