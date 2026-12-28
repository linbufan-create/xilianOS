# SPDX-License-Identifier: GPL-3.0-only
"""Install the makepkg-built vercmp with the UART pacman and run it from RAMFS."""
import argparse
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import tarfile

BUILD = Path(__file__).resolve().parents[1] / "build"
ARCHIVE = "vercmp-3.5.4-1-i386.pkg.tar"


def artifact(name):
    data = (BUILD / name).read_bytes()
    print(name, "SHA256", sha256(data).hexdigest())
    return data


def check_package():
    package = artifact(ARCHIVE)
    payload = artifact("makepkg_vercmp.elf")
    carrier = artifact("pm_vercmp.elf")
    if carrier.count(package) != 1:
        raise AssertionError("Expected one byte-identical makepkg archive in pm_vercmp.elf")
    with tarfile.open(fileobj=BytesIO(package), mode="r:") as tar:
        members = [entry for entry in tar if entry.name == "bin/vercmp"]
        if len(members) != 1 or not members[0].isfile() or not members[0].mode & 0o111:
            raise AssertionError("Expected one executable bin/vercmp")
        if tar.extractfile(members[0]).read() != payload:
            raise AssertionError("bin/vercmp differs from makepkg_vercmp.elf")
    return carrier


def run(kernel, carrier):
    from boot_i386 import boot
    from uart_elf import cases, packets, transfer

    pm = artifact("pacman.elf")
    bootstrap = artifact("pacman_bootstrap.elf")
    if bootstrap.count(pm) != 1:
        raise AssertionError("Rebuild pacman_bootstrap.elf with the current pacman.elf")

    def send(guest, args, reply):
        transfer(guest, "ELF OK\r\n" + reply.replace("\n", "\r\n"), " " + args if args else "")

    token = "38e1b706"
    base = "/ram/t" + token
    tool = base + "/bin/vercmp"
    send(bootstrap, "", "pacman 3.5.4-1 staged in RAMFS\nExit 0")
    send(carrier, "init " + token, "Archive ready\nExit 0")
    send(carrier, "init " + token, "Fixture refused\nExit 1")
    send(pm, f"-U --noconfirm -r {base} {base}/a", "installed vercmp 3.5.4-1\nExit 0")
    send(pm, f"-Q -r {base}", "vercmp 3.5.4-1\nExit 0")
    send(pm, f"-Ql -r {base} vercmp", f"vercmp {tool}\nExit 0")
    send(pm, f"-Qkk -r {base} vercmp", "vercmp: 1 total file, 0 altered files\nExit 0")
    send(carrier, "check " + token, "Payload verified\nExit 0")
    # Numeric ordering, an omitted release and an epoch that outranks pkgver.
    cases.extend([
        (f"linux {tool} 1.9-1 1.10-1", "-1\r\nExit 0"),
        (f"linux {tool} 3.5.4 3.5.4-1", "0\r\nExit 0"),
        (f"linux {tool} 1:1.0-1 9.9-9", "1\r\nExit 0"),
    ])
    send(pm, f"-R --noconfirm -r {base} vercmp", "removed vercmp 3.5.4-1\nExit 0")
    send(pm, f"-Q -r {base} vercmp", 'error: package "vercmp" not found\nExit 1')
    cases.extend([(f"ls {base}/bin", "(empty)"), (f"ls {base}/db/local", "(empty)"),
                  (f"ls {base}/db/db.lck", "Not found")])
    send(carrier, "clean " + token, "Fixture removed\nExit 0")
    cases.extend([(f"ls {base}", "Not found"), ("pacman -Q", "pacman 3.5.4-1\r\nExit 0")])
    # Exercise the documented workflow with the shell's own installed client.
    send(carrier, "put", "Saved /ram/local.pkg.tar\nExit 0")
    send(carrier, "put", "Package transfer refused\nExit 1")
    size = (BUILD / "makepkg_vercmp.elf").stat().st_size
    cases.extend([
        ("pacman -Qpil /ram/local.pkg.tar",
         "Name           : vercmp\r\nVersion        : 3.5.4-1\r\n"
         f"Depends On     : None\r\nInstalled Size : {size} bytes\r\n"
         "Architecture   : i386\r\nDescription    : Compare two package versions with libalpm\r\n\r\n"
         "vercmp /ram/bin/vercmp\r\nExit 0"),
        ("pacman -U --noconfirm /ram/local.pkg.tar", "installed vercmp 3.5.4-1\r\nExit 0"),
        ("pacman -Qkk vercmp", "vercmp: 1 total file, 0 altered files\r\nExit 0"),
        ("linux /ram/bin/vercmp 1.9-1 1.10-1", "-1\r\nExit 0"),
        ("pacman -R --noconfirm vercmp", "removed vercmp 3.5.4-1\r\nExit 0"),
        ("ls /ram/bin/vercmp", "Not found"),
        ("rm /ram/local.pkg.tar", "OK"),
        ("pacman -Q", "pacman 3.5.4-1\r\nExit 0"),
    ])
    for command, _ in cases:
        if len(command) > 63:
            raise AssertionError(f"Shell command too long: {command}")
    image = kernel.read_bytes()
    print(kernel.name, "SHA256", sha256(image).hexdigest())
    boot(image, tuple(cases), packets)
    print("XILIANOS MAKEPKG I386 PASS")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("kernel", nargs="?", type=Path, default=BUILD / "XilianOS.bin")
    parser.add_argument("--check-only", action="store_true", help="verify inputs without Unicorn")
    options = parser.parse_args()
    fixture = check_package()
    if not options.check_only:
        run(options.kernel, fixture)
