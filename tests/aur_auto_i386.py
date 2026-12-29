# SPDX-License-Identifier: GPL-3.0-only
"""Boot XilianOS and exercise an automatic package with the guest pacman."""
import argparse
from hashlib import sha256
import json
from pathlib import Path

from boot_i386 import IMAGE, boot
from uart_elf import cases, packets, transfer


def run(directory):
    info = json.loads((directory / "manifest.json").read_text(encoding="ascii"))
    name, version = info["name"], info["version"]
    if (name, version) == ("rot13", "3-3"):
        commands = [("linux /ram/bin/rot13 XilianOS", "KvyvnaBF \r\nExit 0"),
                    ("linux /ram/bin/rot13 KvyvnaBF", "XilianOS \r\nExit 0")]
    elif name == "bitsample":
        commands = [("linux /ram/bin/bitsample", "3 28\r\nExit 0")]
    else:
        raise ValueError("expected rot13 3-3 or the bitsample test fixture")
    carrier = (directory / f"pm_{name}.elf").read_bytes()
    package = (directory / f"{name}-{version}-i386.pkg.tar").read_bytes()
    elf = (directory / f"{name}.elf").read_bytes()
    if package.count(elf) != 1 or carrier.count(package) != 1:
        raise AssertionError("wrong embedded ELF or archive")
    for path, digest in info["sha256"].items():
        if sha256((directory / path).read_bytes()).hexdigest() != digest:
            raise AssertionError(path)
    bootstrap = IMAGE.with_name("pacman_bootstrap.elf").read_bytes()
    if bootstrap.count(IMAGE.with_name("pacman.elf").read_bytes()) != 1:
        raise AssertionError("rebuild pacman_bootstrap.elf")
    transfer(bootstrap, "ELF OK\r\npacman 3.5.4-1 staged in RAMFS\r\nExit 0")
    transfer(carrier, "ELF OK\r\nSaved /ram/local.pkg.tar\r\nExit 0", " put")
    transfer(carrier, "ELF OK\r\nPackage transfer refused\r\nExit 1", " put")
    cases.extend([
        ("pacman -U --noconfirm /ram/local.pkg.tar", f"installed {name} {version}\r\nExit 0"),
        (f"pacman -Qkk {name}", f"{name}: 1 total file, 0 altered files\r\nExit 0"),
        *commands,
        (f"pacman -R --noconfirm {name}", f"removed {name} {version}\r\nExit 0"),
        (f"ls /ram/bin/{name}", "Not found"),
        ("rm /ram/local.pkg.tar", "OK"),
        ("pacman -Q", "pacman 3.5.4-1\r\nExit 0"),
    ])
    boot(IMAGE.read_bytes(), tuple(cases), packets)
    print("XILIANOS AUTO AUR I386 PASS", name, version)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    run(parser.parse_args().directory)
