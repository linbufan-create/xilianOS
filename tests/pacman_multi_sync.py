# SPDX-License-Identifier: GPL-3.0-only
"""Exercise grouped offline install, removal and rollback with two Linux ELFs."""
from pathlib import Path
import sys
import tarfile

from boot_i386 import IMAGE, boot
from uart_elf import cases, packets, transfer


def image(name):
    return IMAGE.with_name(name + ".elf").read_bytes()


def command(line, expected):
    if len(line) > 63:
        raise AssertionError(line)
    cases.append((line, expected.replace("\n", "\r\n")))


# Match the live commands, including the UART line length limit.
def reason_command(args, expected):
    if len("linux :uart " + args) > 63:
        raise AssertionError(args)
    transfer(image("pacman"), "ELF OK\r\n" + expected.replace("\n", "\r\n"), " " + args)


kernel = Path(sys.argv[1] if len(sys.argv) > 1 else IMAGE).read_bytes()
bootstrap = image("pacman_bootstrap")
if bootstrap.count(image("pacman")) != 1:
    raise AssertionError("Rebuild pacman_bootstrap.elf")
transfer(bootstrap, "ELF OK\r\npacman 3.5.4-1 staged in RAMFS\r\nExit 0")
archives = ["pm_motd_data", "pm_motd_gzip", "pm_deliver_gzip"]
names = ["data.pkg.tar", "app.pkg.tar.gz", "arch.pkg.tar.gz"]
for i, name in enumerate(archives):
    transfer(image(name), "ELF OK\r\nArchive ready\r\nExit 0", f" init 58cd000{i}")
root = "/ram/t58cd0000"
repo = root + "/repo"
# Inspect the carriers' raw and gzip archives before a repo exists.
app = "/ram/t58cd0001/a"
machine = "/ram/t58cd0002/a"
with tarfile.open(IMAGE.with_name("motd-1.0-1-i386.pkg.tar.gz")) as archive:
    app_size = archive.getmember("bin/motd").size
command(f"pacman -Qp {root}/a {app}", "motd-data 1.10-1\nmotd 1.0-1\nExit 0")
command(f"pacman --query --file --quiet {machine}", "machine\nExit 0")
command(f"pacman -Qpil -r {root} {app}",
        "Name           : motd\nVersion        : 1.0-1\n"
        f"Depends On     : motd-data>=1.9\nInstalled Size : {app_size} bytes\n"
        "Architecture   : i386\nDescription    : Print the message of the day\n\n"
        f"motd {root}/bin/motd\nExit 0")
command(f"pacman -Qplq -r {root} {machine}", f"{root}/bin/machine\nExit 0")
command(f"pacman -Qp {root}/db {root}/a",
        f"error: cannot load package archive: {root}/db\nmotd-data 1.10-1\nExit 1")
command("pacman -Qp", "error: no targets specified (use -h for help)\nExit 1")
command(f"pacman -Qpk {app}", "error: invalid option: conflicting local query flags\nExit 1")
command(f"ls {root}/db/db.lck", "Not found")
command(f"ls {root}/db/local", "(empty)")
command(f"ls {root}/bin", "(empty)")
# Supply the consumer first, without a repository. The real UART form
# leaves just enough space for the private root and two short paths.
incoming = "/ram/abc"
command(f"mkdir {incoming}", "OK")
command(f"cp {app} {incoming}/a", "OK")
command(f"cp {root}/a {incoming}/b", "OK")
data_bytes = IMAGE.with_name("motd-data-1.10-1-i386.pkg.tar").stat().st_size
app_bytes = IMAGE.with_name("motd-1.0-1-i386.pkg.tar.gz").stat().st_size
local_plan = f"pacman -Upr{root}"
command(f"write {root}/db/db.lck held", "OK")
command(f"{local_plan} {incoming}/a",
        "error: motd requires motd-data>=1.9\n"
        "error: failed to prepare transaction (could not satisfy dependencies)\nExit 1")
command(f"{local_plan} {incoming}/a {incoming}/b",
        f"{incoming}/b\n{incoming}/a\nExit 0")
command(f"{local_plan} --print-format=%r:%n:%s {incoming}/b",
        f"local:motd-data:{data_bytes}\nExit 0")
command(f"cat {root}/db/db.lck", "held")
command(f"rm {root}/db/db.lck", "OK")
command(f"ls {root}/db/local", "(empty)")
command(f"ls {root}/bin", "(empty)")
local = f" -Ur{root} --noconfirm {incoming}/a {incoming}/b"
if len("linux :uart"+local) != 63:
    raise AssertionError("Expected the full UART line")
transfer(image("pacman"), f"ELF OK\r\nerror: '{incoming}/a': duplicate target\r\nExit 1",
         local[:-1]+"a")
command(f"ls {root}/db/db.lck", "Not found")
command(f"ls {root}/db/local", "(empty)")
command(f"ls {root}/bin", "(empty)")
# Leave eight free nodes: lock, first package, second through desc.
for i in range(29):
    command(f"mkdir /ram/fill{i}", "OK")
command(f"pacman{local}",
        f"error: could not open file {root}/db/local/motd-1.0-1/files: No space left on device\n"
        "error: failed to commit transaction (could not update database)\nExit 1")
command(f"ls {root}/db/db.lck", "Not found")
command(f"ls {root}/db/local", "(empty)")
command(f"ls {root}/bin", "(empty)")
for i in range(29):
    command(f"rmdir /ram/fill{i}", "OK")
reason_command(f"-Ur{root} --noconfirm --asdeps {incoming}/b", "installed motd-data 1.10-1\nExit 0")
command(f"pacman -Qdtq -r {root}", "motd-data\nExit 0")
command(f"pacman -R --noconfirm -r {root} motd-data", "removed motd-data 1.10-1\nExit 0")
transfer(image("pacman"), "ELF OK\r\ninstalled motd-data 1.10-1\r\ninstalled motd 1.0-1\r\nExit 0",
         local)
# Even though motd-data is required, both archives were named on -U.
command(f"pacman -Qeq -r {root}", "motd\nmotd-data\nExit 0")
command(f"pacman -Qd -r {root}", "Exit 1")
command(f"pacman -Qqkk -r {root}", "Exit 0")
command(f"linux {root}/bin/motd", "Welcome to XilianOS, Cyrene!\nExit 0")
command(f"pacman -R --noconfirm -r {root} motd-data motd",
        "removed motd 1.0-1\nremoved motd-data 1.10-1\nExit 0")
command(f"ls {root}/db/db.lck", "Not found")
command(f"ls {root}/db/local", "(empty)")
command(f"ls {root}/bin", "(empty)")
command(f"rm {incoming}/a", "OK")
command(f"rm {incoming}/b", "OK")
command(f"rmdir {incoming}", "OK")
command(f"mkdir {repo}", "OK")
for i, name in enumerate(names):
    command(f"cp /ram/t58cd000{i}/a {repo}/{name}", "OK")
# Check the prepared transaction before installation. A foreign lock must
# survive a successful plan and a target resolution failure.
plan = f"pacman -Sp -r {root}"
command(f"write {root}/db/db.lck held", "OK")
command(f"{plan} motd missing", "error: target not found: missing\nExit 1")
command(f"pacman --sync --print -r {root} motd machine",
        f"{repo}/data.pkg.tar\n{repo}/app.pkg.tar.gz\n{repo}/arch.pkg.tar.gz\nExit 0")
command(f"cat {root}/db/db.lck", "held")
command(f"rm {root}/db/db.lck", "OK")
command(f"{plan} --print-format=%n:%v:%s motd",
        f"motd-data:1.10-1:{data_bytes}\nmotd:1.0-1:{app_bytes}\nExit 0")
command(f'{plan} --print-format "%n %v %s" motd',
        f"motd-data 1.10-1 {data_bytes}\nmotd 1.0-1 {app_bytes}\nExit 0")
command(f"{plan} --noconfirm motd", "error: invalid option\nExit 1")
command(f"ls {root}/db/db.lck", "Not found")
command(f"ls {root}/db/local", "(empty)")
command(f"ls {root}/bin", "(empty)")
install = f"pacman -S --noconfirm -r {root} motd "
command(install + "missing", "error: target not found: missing\nExit 1")
command(install + "motd", "error: duplicate target: motd\nExit 1")
command(f"ls {root}/db/db.lck", "Not found")
command(f"ls {root}/db/local", "(empty)")
command(f"ls {root}/bin", "(empty)")

reason_command(f"-Spr{root} --asdeps --asexplicit motd",
               "error: invalid option: conflicting install reasons\nExit 1")
reason_command(f"-Sr{root} --noconfirm --asexplicit motd",
               "installed motd-data 1.10-1\ninstalled motd 1.0-1\nExit 0")
command(f"pacman -Qeq -r {root}", "motd\nmotd-data\nExit 0")
command(f"pacman -Qd -r {root}", "Exit 1")
command(f"pacman -R --noconfirm -r {root} motd-data motd",
        "removed motd 1.0-1\nremoved motd-data 1.10-1\nExit 0")
command(f"ls {root}/db/db.lck", "Not found")
command(f"ls {root}/db/local", "(empty)")
command(f"ls {root}/bin", "(empty)")

# The private trees, repository and bootstrap occupy 28 of the 64 nodes.
# Leave 12 for the lock, two whole packages and the last through desc.
for i in range(24):
    command(f"mkdir /ram/fill{i}", "OK")
command(install + "machine",
        f"error: could not open file {root}/db/local/machine-1.0-1/files: No space left on device\n"
        "error: failed to commit transaction (could not update database)\nExit 1")
command(f"ls {root}/db/db.lck", "Not found")
command(f"ls {root}/db/local", "(empty)")
command(f"ls {root}/bin", "(empty)")
for i in range(24):
    command(f"rmdir /ram/fill{i}", "OK")
command(install + "machine",
        "installed motd-data 1.10-1\ninstalled motd 1.0-1\ninstalled machine 1.0-1\nExit 0")
command(f"pacman --query --explicit -r {root}", "machine 1.0-1\nmotd 1.0-1\nExit 0")
command(f"pacman -Qdt -r {root}", "Exit 1")
command(f"{plan} --needed motd machine", "Exit 0")
command(f"pacman -Sr{root} --noconfirm --needed motd machine",
        "warning: motd-1.0-1 is up to date -- skipping\n"
        "warning: machine-1.0-1 is up to date -- skipping\n there is nothing to do\nExit 0")
command(f"pacman -Qqkk -r {root}", "Exit 0")
command(f"linux {root}/bin/motd", "Welcome to XilianOS, Cyrene!\nExit 0")
command(f"linux {root}/bin/machine -m", "i386\nExit 0")
# Preview uses only the installed metadata and snapshots. The provider
# appears first on the command line but must be removed after its consumer.
preview = f"pacman -Rp -r {root}"
command(f"write {root}/db/db.lck held", "OK")
command(f"pacman --query --deps -r {root}", "motd-data 1.10-1\nExit 0")
command(f"{preview} motd-data",
        "error: motd requires motd-data>=1.9\n"
        "error: failed to prepare transaction (could not satisfy dependencies)\nExit 1")
command(f"pacman --remove --print -r {root} motd-data motd",
        "motd-1.0-1\nmotd-data-1.10-1\nExit 0")
command(f"{preview} --print-format=%r:%n:%s motd", f"local:motd:{app_size}\nExit 0")
command(f"cat {root}/db/db.lck", "held")
command(f"rm {root}/db/db.lck", "OK")
command(f"{preview} --noconfirm motd", "error: invalid option\nExit 1")
command(f"{preview} machine motd-data motd",
        "machine-1.0-1\nmotd-1.0-1\nmotd-data-1.10-1\nExit 0")
command(f"ls {root}/db/db.lck", "Not found")
command(f"pacman -Qqkk -r {root}", "Exit 0")
remove = f"pacman -R --noconfirm -r {root} "
command(remove + "motd", "removed motd 1.0-1\nExit 0")
command(f"pacman -Qdt -r {root}", "motd-data 1.10-1\nExit 0")
command(f"pacman -Qetq -r {root}", "machine\nExit 0")
# An explicitly requested installed dependency may be skipped in a group.
command(f"pacman -Sr{root} --noconfirm --needed motd motd-data",
        "warning: motd-data-1.10-1 is up to date -- skipping\ninstalled motd 1.0-1\nExit 0")
command(f"pacman -Qqkk -r {root}", "Exit 0")
command(f"pacman -Qdt -r {root}", "Exit 1")
command(f"pacman -Qdq -r {root}", "motd-data\nExit 0")
command(f"pacman -R -r {root} motd-data motd",
        "error: invalid option: specify --noconfirm and at least one package name\nExit 1")
command(remove + "motd motd", "error: 'motd': duplicate target\nExit 1")
command(remove + "motd-data machine",
        "error: motd requires motd-data>=1.9\n"
        "error: failed to prepare transaction (could not satisfy dependencies)\nExit 1")
command(f"ls {root}/db/db.lck", "Not found")
command(f"pacman -Qqkk -r {root}", "Exit 0")

# Hold the last database directory busy. The other two packages have
# already been removed when rmdir fails. Both binaries must run again.
group = remove + "machine motd-data motd"
command(f"cd {root}/db/local/motd-data-1.10-1", "OK")
command(group, "error: failed to commit transaction (could not remove database entry)\nExit 1")
command("cd /ram", "OK")
command(f"ls {root}/db/db.lck", "Not found")
command(f"pacman -Qkk -r {root}", "machine: 1 total file, 0 altered files\n"
        "motd: 1 total file, 0 altered files\nmotd-data: 1 total file, 0 altered files\nExit 0")
command(f"linux {root}/bin/motd", "Welcome to XilianOS, Cyrene!\nExit 0")
command(f"linux {root}/bin/machine -m", "i386\nExit 0")
command(f"pacman -Qdq -r {root}", "motd-data\nExit 0")
command(group, "removed machine 1.0-1\nremoved motd 1.0-1\nremoved motd-data 1.10-1\nExit 0")
command(f"ls {root}/db/db.lck", "Not found")
command(f"ls {root}/db/local", "(empty)")
command(f"ls {root}/bin", "(empty)")
command(install + "machine",
        "installed motd-data 1.10-1\ninstalled motd 1.0-1\ninstalled machine 1.0-1\nExit 0")
for name in "machine", "motd", "motd-data":
    version = "1.10-1" if name == "motd-data" else "1.0-1"
    command(remove + name, f"removed {name} {version}\nExit 0")
for name in names:
    command(f"rm {repo}/{name}", "OK")
command(f"rmdir {repo}", "OK")
for i, name in enumerate(archives):
    transfer(image(name), "ELF OK\r\nFixture removed\r\nExit 0", f" clean 58cd000{i}")
command("pacman -Qkk", "pacman: 2 total files, 0 altered files\nExit 0")
boot(kernel, tuple(cases), packets)
print("XILIANOS PACMAN INSTALL REASON OVERRIDES PASS")
print("XILIANOS PACMAN INSTALL REASONS AND ORPHANS PASS")
print("XILIANOS PACMAN ARCHIVE PRINT PASS")
print("XILIANOS PACMAN MULTI-ARCHIVE INSTALL AND ROLLBACK PASS")
print("XILIANOS PACMAN REMOVAL PRINT PASS")
print("XILIANOS PACMAN OFFLINE PRINT PASS")
print("XILIANOS PACMAN PACKAGE FILE QUERY PASS")
print("XILIANOS PACMAN MULTI-REMOVE ROLLBACK PASS")
print("XILIANOS PACMAN MULTI-TARGET SYNC PASS")
