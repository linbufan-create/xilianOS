# SPDX-License-Identifier: GPL-3.0-only
"""Run the four-ELF package in the real kernel under Unicorn, including rollback."""
from pathlib import Path
import sys
from boot_i386 import IMAGE, boot
from uart_elf import cases, packets, transfer

kernel = Path(sys.argv[1] if len(sys.argv) > 1 else IMAGE).read_bytes()
bootstrap = IMAGE.with_name("pacman_bootstrap.elf").read_bytes()
pm = IMAGE.with_name("pacman.elf").read_bytes()
raw = IMAGE.with_name("pm_tools.elf").read_bytes()
compressed = IMAGE.with_name("pm_tools_gzip.elf").read_bytes()
gzip = IMAGE.with_name("xostools-1.0-1-i386.pkg.tar.gz").read_bytes()
if bootstrap.count(pm) != 1 or compressed.count(gzip) != 1:
    raise AssertionError("Rebuild the bootstrap and tools demo")
tools = ("echo", "id", "uname", "wc")
token = "ab5416dc"
base = "/ram/t" + token


def send(elf, args, expected):
    if len("linux :uart " + args) > 63:
        raise AssertionError("Overlong UART command")
    transfer(elf, "ELF OK\r\n" + expected.replace("\n", "\r\n"), " " + args if args else "")


def start():
    send(bootstrap, "", "pacman 3.5.4-1 staged in RAMFS\nExit 0")


def run():
    boot(kernel, tuple(cases), packets)
    cases.clear()
    packets.clear()


# Match the real board test, including late verification via a separate ELF.
start()
send(compressed, "init " + token, "Archive ready\nExit 0")
install = f"-U --noconfirm -r {base} {base}/a"
send(pm, install, "installed xostools 1.0-1\nExit 0")
send(pm, install, f"error: '{base}/a': duplicate target\nExit 1")
send(pm, f"-Q -r {base}", "xostools 1.0-1\nExit 0")
send(pm, f"-Ql -r {base} xostools",
     "".join(f"xostools {base}/bin/{name}\n" for name in tools) + "Exit 0")
send(raw, "check " + token, "Payload verified\nExit 0")
send(pm, f"-Qk -r {base} xostools", "xostools: 4 total files, 0 missing files\nExit 0")
send(pm, f"-Qqk -r {base} xostools", "Exit 0")
send(pm, f"-Qkk -r {base} xostools", "xostools: 4 total files, 0 altered files\nExit 0")
cases.extend([
    (f"linux {base}/bin/echo Tang Nano 20K", "Tang Nano 20K\r\nExit 0"),
    (f"linux {base}/bin/id", "uid=1000 gid=1000\r\nExit 0"),
    (f"linux {base}/bin/uname -m", "i386\r\nExit 0"),
    (f"linux {base}/bin/wc -c {base}/a", f"{len(gzip)} {base}/a\r\nExit 0"),
])
send(pm, f"-R --noconfirm -r {base} xostools", "removed xostools 1.0-1\nExit 0")
send(pm, f"-Q -r {base} xostools", 'error: package "xostools" not found\nExit 1')
cases.extend([(f"ls {base}/bin", "(empty)"), (f"ls {base}/db/local", "(empty)")])
send(compressed, "clean " + token, "Fixture removed\nExit 0")
cases.extend([(f"ls {base}", "Not found"), ("pacman -Q", "pacman 3.5.4-1\r\nExit 0")])
run()

# Leave room for lock + one payload, then for all four payloads + directory
# + desc. Both failures must preserve the original single-package database.
start()
send(raw, "put", "Saved /ram/local.pkg.tar\nExit 0")
add = "pacman -U --noconfirm /ram/local.pkg.tar"
remove = "pacman -R --noconfirm xostools"
for n in range(52):
    cases.append((f"mkdir /ram/d{n}", "OK"))
cases.append((add, "error: failed to commit transaction (not enough free disk space)\r\nExit 1"))
for remaining in (47, 0):
    for name in tools:
        cases.append(("ls /ram/bin/" + name, "Not found"))
    cases.extend([("ls /ram/db/db.lck", "Not found"),
                  ("ls /ram/db/local/xostools-1.0-1", "Not found"),
                  ("pacman -Q", "pacman 3.5.4-1\r\nExit 0")])
    for n in range(remaining, 52 if remaining else 47):
        cases.append((f"rmdir /ram/d{n}", "OK"))
    if remaining:
        cases.append((add, "error: could not open file /ram/db/local/xostools-1.0-1/files: "
                      "No space left on device\r\n"
                      "error: failed to commit transaction (could not update database)\r\nExit 1"))
cases.extend([
    ("write /ram/bin/wc keep", "OK"),
    (add, "error: failed to prepare transaction (conflicting files)\r\nExit 1"),
    ("cat /ram/bin/wc", "keep"),
    ("ls /ram/bin/echo", "Not found"),
    ("rm /ram/bin/wc", "OK"),
    (add, "installed xostools 1.0-1\r\nExit 0"),
    ("xpm -Q", "Not installed"),
    ("xpm -R echo", "Not installed"),
    ("xpm -S echo", "File exists, not managed"),
    ("write /ram/bin/wc preserved", "OK"),
    (remove, "error: failed to commit transaction (could not remove database entry)\r\nExit 1"),
    ("cat /ram/bin/wc", "preserved"),
    ("linux /ram/bin/echo still here", "still here\r\nExit 0"),
    ("pacman -Qk xostools", "xostools: 4 total files, 0 missing files\r\nExit 0"),
    ("pacman -Qqkk xostools", "xostools /ram/bin/wc\r\nExit 1"),
    ("rm /ram/bin/wc", "OK"),
    ("pacman -Qqkk xostools", "xostools /ram/bin/wc\r\nExit 1"),
    ("pacman -Qqk xostools", "xostools /ram/bin/wc\r\nExit 1"),
    (remove, "error: failed to prepare transaction (cannot remove all files for package)\r\nExit 1"),
    ("linux /ram/bin/id -u", "1000\r\nExit 0"),
    ("pacman -Q xostools", "xostools 1.0-1\r\nExit 0"),
    ("ls /ram/db/db.lck", "Not found"),
])
run()
print("XILIANOS PACMAN MULTI-FILE PASS")
