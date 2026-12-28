# SPDX-License-Identifier: GPL-3.0-only
"""Boot the kernel and exercise version checks across independent i386 clients."""
from pathlib import Path
import sys
from boot_i386 import IMAGE, boot
from uart_elf import cases, packets, transfer

kernel = Path(sys.argv[1] if len(sys.argv) > 1 else IMAGE).read_bytes()
pm = IMAGE.with_name("pacman.elf").read_bytes()
bootstrap = IMAGE.with_name("pacman_bootstrap.elf").read_bytes()
data = IMAGE.with_name("pm_motd_data.elf").read_bytes()
app = IMAGE.with_name("pm_motd_gzip.elf").read_bytes()
check = IMAGE.with_name("pm_motd.elf").read_bytes()
if bootstrap.count(pm) != 1:
    raise AssertionError("Rebuild pacman_bootstrap.elf")
refused = ("error: motd requires motd-data>=1.9\n"
           "error: failed to prepare transaction (could not satisfy dependencies)\nExit 1")
welcome = "Welcome to XilianOS, Cyrene!\r\nExit 0"


def send(elf, args, expected):
    if len("linux :uart " + args) > 63:
        raise AssertionError("Overlong UART command")
    transfer(elf, "ELF OK\r\n" + expected.replace("\n", "\r\n"), " " + args if args else "")


def run():
    boot(kernel, tuple(cases), packets)
    cases.clear()
    packets.clear()


token, other = "ab156542", "a6d46913"
base = "/ram/t" + token
second = "/ram/t" + other
install = f"-U --noconfirm -r {base}"
remove = f"-R --noconfirm -r {base}"
send(bootstrap, "", "pacman 3.5.4-1 staged in RAMFS\nExit 0")
send(data, "init " + token, "Archive ready\nExit 0")
send(app, "init " + other, "Archive ready\nExit 0")
send(pm, f"-T -r {base} motd-data>=1.9", "motd-data>=1.9\nExit 127")
send(pm, install + f" {second}/a", refused)
cases.extend([(f"ls {base}/bin", "(empty)"), (f"ls {base}/db/local", "(empty)"),
              (f"ls {base}/db/db.lck", "Not found")])
send(pm, install + f" {base}/a", "installed motd-data 1.10-1\nExit 0")
send(pm, f"-T -r {base} motd-data>=1.9", "Exit 0")
send(pm, f"-T -r {base} motd-data>=1.11", "motd-data>=1.11\nExit 127")
stored = IMAGE.with_name("motd-1.0-1-i386.pkg.tar.gz").stat().st_size
cases.append((f"pacman -Upr{base} --print-format=%r:%s {second}/a",
              f"local:{stored}\r\nExit 0"))
send(pm, install + f" {second}/a", "installed motd 1.0-1\nExit 0")
send(pm, f"-Q -r {base}", "motd 1.0-1\nmotd-data 1.10-1\nExit 0")
send(pm, f"-T -r {base} motd motd-data=1.10", "Exit 0")
send(pm, remove + " motd-data", refused)
send(check, "check " + token, "Payload verified\nExit 0")
send(data, "check " + token, "Payload verified\nExit 0")
cases.append((f"linux {base}/bin/motd", welcome))
send(pm, remove + " motd", "removed motd 1.0-1\nExit 0")
send(pm, remove + " motd-data", "removed motd-data 1.10-1\nExit 0")
cases.extend([(f"ls {base}/bin", "(empty)"), (f"ls {base}/db/local", "(empty)")])
send(app, "clean " + other, "Fixture removed\nExit 0")
send(data, "clean " + token, "Fixture removed\nExit 0")
cases.extend([(f"ls {second}", "Not found"), (f"ls {base}", "Not found"),
              ("pacman -Q", "pacman 3.5.4-1\r\nExit 0")])
run()

# Exercise the documented commands with a resident client. Changing the data
# file must change the output, proving the ELF actually reads its dependency.
send(bootstrap, "", "pacman 3.5.4-1 staged in RAMFS\nExit 0")
send(data, "put", "Saved /ram/local.pkg.tar\nExit 0")
send(app, "put", "Saved /ram/local.pkg.tar.gz\nExit 0")
group = "pacman -U --noconfirm /ram/local.pkg.tar.gz /ram/local.pkg.tar"
if len(group) > 63:
    raise AssertionError("Documented local group exceeds shell line limit")
plan = "-Up /ram/local.pkg.tar.gz /ram/local.pkg.tar"
ordered = "/ram/local.pkg.tar\n/ram/local.pkg.tar.gz\nExit 0"
send(pm, plan, ordered)
cases.extend([
    ("pacman " + plan, ordered.replace("\n", "\r\n")),
    ("pacman -Up --print-format=%r/%n-%v /ram/local.pkg.tar", "local/motd-data-1.10-1\r\nExit 0"),
    ("pacman -Q", "pacman 3.5.4-1\r\nExit 0"),
    (group, "installed motd-data 1.10-1\r\ninstalled motd 1.0-1\r\nExit 0"),
    ("pacman -Qqkk", "Exit 0"),
    ("linux /ram/bin/motd", welcome),
    ("pacman -R --noconfirm motd-data motd", "removed motd 1.0-1\r\nremoved motd-data 1.10-1\r\nExit 0"),
    ("pacman -U --noconfirm /ram/local.pkg.tar.gz", refused.replace("\n", "\r\n")),
    ("pacman -U --noconfirm /ram/local.pkg.tar", "installed motd-data 1.10-1\r\nExit 0"),
    ("pacman --deptest motd-data>=1.9", "Exit 0"),
    ("pacman -U --noconfirm /ram/local.pkg.tar.gz", "installed motd 1.0-1\r\nExit 0"),
    ("linux /ram/bin/motd", welcome),
    ("pacman -R --noconfirm motd-data", refused.replace("\n", "\r\n")),
    ("write /ram/bin/motd.txt reader-test", "OK"),
    ("linux /ram/bin/motd", "reader-test\r\nExit 0"),
    ("pacman -R --noconfirm motd", "removed motd 1.0-1\r\nExit 0"),
    ("pacman -R --noconfirm motd-data",
     "error: failed to commit transaction (could not remove database entry)\r\nExit 1"),
    ("cat /ram/bin/motd.txt", "reader-test"),
])
run()
print("XILIANOS PACMAN UART AND RESIDENT ARCHIVE PRINT PASS")
print("XILIANOS PACMAN RESIDENT ARCHIVE GROUP PASS")
print("XILIANOS PACMAN DEPENDENCIES PASS")
