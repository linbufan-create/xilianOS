# SPDX-License-Identifier: GPL-3.0-only
"""Run -Rs on the i386 kernel with the machine and --motd demo fixtures."""
import argparse
from pathlib import Path
import sys

from boot_i386 import IMAGE, boot
from uart_elf import cases, packets, transfer

sys.path.insert(0, str(IMAGE.parents[1] / "scripts"))
from pacman_demo import package


def image(name):
    return IMAGE.with_name(name + ".elf").read_bytes()


def command(line, expected):
    if len(line) > 63:
        raise AssertionError(line)
    cases.append((line, expected.replace("\n", "\r\n")))


def send(elf, args, expected):
    if len("linux :uart " + args) > 63:
        raise AssertionError(args)
    transfer(elf, "ELF OK\r\n" + expected.replace("\n", "\r\n"), " " + args if args else "")


def consumer(name, spec):
    # Use only init/clean, which copy and verify the complete raw archive.
    # Substitute the same-size tar in memory, never patch a file on disk.
    carrier = image("pm_motd_data")
    original = IMAGE.with_name("motd-data-1.10-1-i386.pkg.tar").read_bytes()
    archive, _ = package(name, "Additional consumer", {f"bin/{name}": b"read\n"},
                         deps=(spec,), mode=0o644)
    if len(archive) != len(original) or carrier.count(original) != 1:
        raise AssertionError("Rebuild the --motd fixtures")
    return carrier.replace(original, archive)


parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("kernel", nargs="?", type=Path, default=IMAGE)
kernel = parser.parse_args().kernel.read_bytes()
bootstrap = image("pacman_bootstrap")
pm = image("pacman")
if bootstrap.count(pm) != 1:
    raise AssertionError("Rebuild pacman_bootstrap.elf")
send(bootstrap, "", "pacman 3.5.4-1 staged in RAMFS\nExit 0")
carriers = [image("pm_motd_data"), image("pm_motd_gzip"), image("pm_deliver_gzip"),
            consumer("peer", "motd-data=1.10"), consumer("cover", "motd>=1")]
names = ["data.pkg.tar", "app.pkg.tar.gz", "machine.pkg.tar.gz", "peer.pkg.tar", "cover.pkg.tar"]
base = "/ram/t610a0000"
repo = base + "/repo"
lock = base + "/db/db.lck"
for i, carrier in enumerate(carriers):
    send(carrier, f"init 610a000{i}", "Archive ready\nExit 0")
command(f"mkdir {repo}", "OK")
for i, name in enumerate(names):
    command(f"cp /ram/t610a000{i}/a {repo}/{name}", "OK")

add = f"pacman -S --noconfirm -r {base}"
remove = f"pacman -Rs --noconfirm -r {base}"
preview = f"pacman -Rsp -r {base}"
installed = "installed motd-data 1.10-1\ninstalled motd 1.0-1\n"
pair = "motd-1.0-1\nmotd-data-1.10-1\nExit 0"
removed = "removed motd 1.0-1\nremoved motd-data 1.10-1\nExit 0"
refused = ("error: motd requires motd-data>=1.9\n"
           "error: failed to prepare transaction (could not satisfy dependencies)\nExit 1")

# An explicitly installed provider must survive even its last consumer.
send(pm, f"-Sr{base} --noconfirm --asexplicit motd", installed + "Exit 0")
send(pm, f"-Rsp -r {base} motd", "motd-1.0-1\nExit 0")
command(f"{remove} motd", "removed motd 1.0-1\nExit 0")
command(f"pacman -Qetq -r {base}", "motd-data\nExit 0")
command(f"pacman -R --noconfirm -r {base} motd-data", "removed motd-data 1.10-1\nExit 0")

# Reach two successive automatic dependencies without naming either one.
command(f"{add} cover", installed + "installed cover 1.0-1\nExit 0")
command(f"pacman --remove --recursive --print -r {base} -- cover", "cover-1.0-1\n" + pair)
command(f"{remove} cover", "removed cover 1.0-1\n" + removed)
command(f"ls {base}/db/local", "(empty)")
command(f"ls {base}/bin", "(empty)")

# Protect a provider shared with a second installed consumer. An unrelated
# package stays installed even when the last consumer is later removed.
command(f"{add} motd machine", installed + "installed machine 1.0-1\nExit 0")
command(f"{add} peer", "installed peer 1.0-1\nExit 0")
command(f"{preview} motd", "motd-1.0-1\nExit 0")
command(f"{preview} motd peer", "motd-1.0-1\npeer-1.0-1\nmotd-data-1.10-1\nExit 0")
command(f"{remove} motd", "removed motd 1.0-1\nExit 0")
command(f"pacman -Qdq -r {base}", "motd-data\nExit 0")
command(f"pacman -Qdt -r {base}", "Exit 1")
command(f"{remove} peer", "removed peer 1.0-1\nremoved motd-data 1.10-1\nExit 0")
command(f"{add} motd", installed + "Exit 0")

# The preview must work under a foreign lock. Naming the provider alone
# must not cascade into its consumer, even in a write transaction.
command(f"write {lock} held", "OK")
send(pm, f"-Rsp -r {base} motd", pair)
command(f"pacman -Rspr{base} --print-format=%r:%n motd", "local:motd\nlocal:motd-data\nExit 0")
command(f"{preview} motd-data", refused)
command(f"cat {lock}", "held")
command(f"rm {lock}", "OK")
command(f"{remove} motd-data", refused)
command(f"{preview} --noconfirm motd", "error: invalid option\nExit 1")
command(f"ls {lock}", "Not found")
command(f"pacman -Qqkk -r {base}", "Exit 0")

# Corrupt the auto-selected provider, preserving its length and mode.
# Neither operation may print an early success or remove the consumer.
data = base + "/bin/motd.txt"
damaged = "error: failed to prepare transaction (could not remove database entry)\nExit 1"
command(f"cp {data} {base}/saved", "OK")
command(f"write {data} Welcome to XilianOS, Cyrene!!", "OK")
command(f"{preview} motd", damaged)
command(f"{remove} motd", damaged)
command(f"pacman -Qq -r {base}", "machine\nmotd\nmotd-data\nExit 0")
command(f"pacman -Qqkk -r {base}", f"motd-data {data}\nExit 1")
command(f"rm {data}", "OK")
command(f"cp {base}/saved {data}", "OK")
command(f"rm {base}/saved", "OK")
command(f"pacman -Qqkk -r {base}", "Exit 0")

# Emulator only. Holding the final provider directory busy forces rollback
# after the consumer has gone. Recheck the reason, payload and executable.
command(f"cd {base}/db/local/motd-data-1.10-1", "OK")
command(f"{remove} motd",
        "error: failed to commit transaction (could not remove database entry)\nExit 1")
command("cd /ram", "OK")
command(f"ls {lock}", "Not found")
command(f"pacman -Qdq -r {base}", "motd-data\nExit 0")
command(f"pacman -Qqkk -r {base}", "Exit 0")
command(f"linux {base}/bin/motd", "Welcome to XilianOS, Cyrene!\nExit 0")
send(pm, f"-Rs --noconfirm -r {base} motd", removed)
command(f"pacman -Q -r {base}", "machine 1.0-1\nExit 0")
command(f"ls {base}/bin/motd", "Not found")
command(f"ls {base}/bin/motd.txt", "Not found")
command(f"linux {base}/bin/machine -m", "i386\nExit 0")
command(f"{add} motd", installed + "Exit 0")
command(f"pacman -Qqkk -r {base}", "Exit 0")
command(f"{remove} motd", removed)
command(f"pacman -R --noconfirm -r {base} machine", "removed machine 1.0-1\nExit 0")
command(f"ls {lock}", "Not found")
command(f"ls {base}/db/local", "(empty)")
command(f"ls {base}/bin", "(empty)")
for name in names:
    command(f"rm {repo}/{name}", "OK")
command(f"rmdir {repo}", "OK")
for i, carrier in enumerate(carriers):
    send(carrier, f"clean 610a000{i}", "Fixture removed\nExit 0")
    command(f"ls /ram/t610a000{i}", "Not found")
command("pacman -Qkk", "pacman: 2 total files, 0 altered files\nExit 0")
boot(kernel, tuple(cases), packets)
print("XILIANOS PACMAN RECURSIVE REMOVE PASS")
