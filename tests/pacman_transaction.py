# SPDX-License-Identifier: GPL-3.0-only
"""Boot the full kernel, exercise the shell client and isolated UART client."""
from pathlib import Path
import sys
from boot_i386 import IMAGE, boot
from uart_elf import cases, packets, transfer


kernel = Path(sys.argv[1] if len(sys.argv) > 1 else IMAGE).read_bytes()
pm = IMAGE.with_name("pacman.elf").read_bytes()
bootstrap = IMAGE.with_name("pacman_bootstrap.elf").read_bytes()
carrier = IMAGE.with_name("pm_deliver.elf").read_bytes()
compressed = IMAGE.with_name("pm_deliver_gzip.elf").read_bytes()
gzip = IMAGE.with_name("machine-1.0-1-i386.pkg.tar.gz").read_bytes()
if compressed.count(gzip) != 1 or IMAGE.with_name("machine.elf").read_bytes() in compressed:
    raise AssertionError("Expected only the compressed package in the gzip transport")
external = IMAGE.with_name("pm_transfer.elf").read_bytes()
if external.count(IMAGE.with_name("machine-1.0-1-i386.pkg.tar").read_bytes()) != 1:
    raise AssertionError("Wrap the same demo archive with --archive before testing")
if bootstrap.count(pm) != 1 or carrier.count(IMAGE.with_name("machine.elf").read_bytes()) != 1:
    raise AssertionError("Rebuild demo and stage guests")


def send(guest, args, reply):
    if len("linux :uart " + args) > 63:
        raise AssertionError("Command exceeds the serial shell limit")
    transfer(guest, "ELF OK\r\n" + reply.replace("\n", "\r\n"), " " + args if args else "")


def run():
    boot(kernel, tuple(cases), packets)
    cases.clear()
    packets.clear()


token = "157a92a0"
base = "/ram/t" + token
for transfer_guest in (carrier, compressed):
    send(bootstrap, "", "pacman 3.5.4-1 staged in RAMFS\nExit 0")
    send(transfer_guest, "init " + token, "Archive ready\nExit 0")
    send(transfer_guest, "init " + token, "Fixture refused\nExit 1")
    install = f"-U --noconfirm -r {base} {base}/a"
    send(pm, install, "installed machine 1.0-1\nExit 0")
    send(pm, install, f"error: '{base}/a': duplicate target\nExit 1")
    send(pm, f"-Q -r {base}", "machine 1.0-1\nExit 0")
    send(pm, f"-Qs -r {base} uname", "local/machine 1.0-1\n    Query the Linux uname system call\nExit 0")
    send(pm, f"-Ql -r {base} machine", f"machine {base}/bin/machine\nExit 0")
    send(pm, f"-Qk -r {base} machine", "machine: 1 total file, 0 missing files\nExit 0")
    send(pm, f"-Qqk -r {base} machine", "Exit 0")
    send(carrier, "check " + token, "Payload verified\nExit 0")
    cases.append((f"linux {base}/bin/machine -m", "i386\r\nExit 0"))
    send(pm, f"-R --noconfirm -r {base} machine", "removed machine 1.0-1\nExit 0")
    send(pm, f"-Q -r {base} machine", 'error: package "machine" not found\nExit 1')
    cases.extend([(f"ls {base}/bin", "(empty)"), (f"ls {base}/db/local", "(empty)")])
    send(transfer_guest, "clean " + token, "Fixture removed\nExit 0")
    cases.extend([(f"ls {base}", "Not found"), ("pacman -Q", "pacman 3.5.4-1\r\nExit 0")])
    run()

# Flip only the first byte of the gzip CRC. The UART checksum still matches
# the transferred ELF. The guest must reject the package before writing a file.
invalid = compressed.replace(gzip, gzip[:-8] + bytes([gzip[-8] ^ 1]) + gzip[-7:])
send(bootstrap, "", "pacman 3.5.4-1 staged in RAMFS\nExit 0")
send(invalid, "put", "Saved /ram/local.pkg.tar.gz\nExit 0")
cases.extend([
    ("pacman -U --noconfirm /ram/local.pkg.tar.gz",
     "error: '/ram/local.pkg.tar.gz': invalid or corrupted package\r\nExit 1"),
    ("ls /ram/db/db.lck", "Not found"),
    ("ls /ram/bin/machine", "Not found"),
    ("pacman -Q", "pacman 3.5.4-1\r\nExit 0"),
    ("rm /ram/local.pkg.tar.gz", "OK"),
])
send(compressed, "put", "Saved /ram/local.pkg.tar.gz\nExit 0")
cases.extend([
    ("pacman -U --noconfirm /ram/local.pkg.tar.gz", "installed machine 1.0-1\r\nExit 0"),
    ("pacman -Qk", "machine: 1 total file, 0 missing files\r\n"
                   "pacman: 2 total files, 0 missing files\r\nExit 0"),
    ("linux /ram/bin/machine -m", "i386\r\nExit 0"),
    ("rm /ram/bin/machine", "OK"),
    ("pacman -Qk machine", "warning: machine: /ram/bin/machine (No such file or directory)\r\n"
                          "machine: 1 total file, 1 missing file\r\nExit 1"),
    ("pacman -Qqk machine", "machine /ram/bin/machine\r\nExit 1"),
])
run()

# A resident client can use the same tar, without a host ELF transfer per command.
send(bootstrap, "", "pacman 3.5.4-1 staged in RAMFS\nExit 0")
send(external, "put", "Saved /ram/local.pkg.tar\nExit 0")
send(carrier, "put", "Package transfer refused\nExit 1")
add = "pacman -U --noconfirm /ram/local.pkg.tar"
remove = "pacman -R --noconfirm machine"
# 63 usable nodes minus 8 bootstrap and 1 archive. Leave room for db.lck,
# payload, directory and desc but not files. All four must be rolled back.
for n in range(50):
    cases.append((f"mkdir /ram/d{n}", "OK"))
cases.extend([
    (add, "error: could not open file /ram/db/local/machine-1.0-1/files: No space left on device\r\n"
          "error: failed to commit transaction (could not update database)\r\nExit 1"),
    ("ls /ram/bin/machine", "Not found"), ("ls /ram/db/db.lck", "Not found"),
    ("ls /ram/db/local/machine-1.0-1", "Not found"),
])
for n in range(50):
    cases.append((f"rmdir /ram/d{n}", "OK"))
cases.extend([
    (add, "installed machine 1.0-1\r\nExit 0"),
    ("pacman -Q", "machine 1.0-1\r\npacman 3.5.4-1\r\nExit 0"),
    ("linux /ram/bin/machine -m", "i386\r\nExit 0"),
    ("cd /ram/db/local/machine-1.0-1", "OK"),
    (remove, "error: failed to commit transaction (could not remove database entry)\r\nExit 1"),
    ("cd /ram", "OK"),
    ("pacman -Ql machine", "machine /ram/bin/machine\r\nExit 0"),
    ("pacman --query --search MACH linux", "local/machine 1.0-1\r\n    Query the Linux uname system call\r\nExit 0"),
    (remove, "removed machine 1.0-1\r\nExit 0"),
    ("pacman -Qsq uname", "Exit 1"),
    (add, "installed machine 1.0-1\r\nExit 0"),
    ("write /ram/bin/machine preserved", "OK"),
    # -Qk checks existence only. Removal also checks the payload fingerprint.
    ("pacman -Qk machine", "machine: 1 total file, 0 missing files\r\nExit 0"),
    (remove, "error: failed to commit transaction (could not remove database entry)\r\nExit 1"),
    ("cat /ram/bin/machine", "preserved"),
    ("pacman -Q machine", "machine 1.0-1\r\nExit 0"),
])
run()
print("XILIANOS PACMAN TRANSACTION PASS")
