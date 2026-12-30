# SPDX-License-Identifier: GPL-3.0-only
"""Boot XilianOS and exercise an automatic package with the guest pacman."""
import argparse
from hashlib import sha256
import json
from pathlib import Path

from boot_i386 import IMAGE, boot
from uart_elf import cases, packets, transfer


def run(directory, *, allow_unprobed=False):
    info = json.loads((directory / "manifest.json").read_text(encoding="ascii"))
    name, version = info["name"], info["version"]
    if (name, version) == ("rot13", "3-3"):
        commands = [("linux /ram/bin/rot13 XilianOS", "KvyvnaBF \r\nExit 0"),
                    ("linux /ram/bin/rot13 KvyvnaBF", "XilianOS \r\nExit 0")]
    elif (name, version) == ("hexd", "1.1.0-1"):
        commands = [("write /ram/test XOS!", "OK"),
                    ("linux /ram/bin/hexd -p -w 4 /ram/test", "    0000  58 4f 53 21  XOS!\r\nExit 0")]
    elif (name, version) == ("xdump", "1.0.0-1"):
        commands = [("write /ram/test XOS!", "OK"),
                    ("linux /ram/bin/xdump -w 4 /ram/test",
                     "00000000  58 4f  53 21  |XOS!|\r\n00000004\r\nExit 0")]
    elif (name, version) == ("minised", "1.16-2"):
        commands = [("write /ram/msg red-red", "OK"),
                    ("linux /ram/bin/minised s/red/blue/g /ram/msg", "blue-blue\r\nExit 0"),
                    ("linux /ram/bin/minised s/red/blue/ /ram/msg", "blue-red\r\nExit 0"),
                    ("cat /ram/msg", "red-red")]
    elif (name, version) == ("urlencode", "1.6.0-1"):
        commands = [("cd /ram/bin", "OK")]
    elif (name, version) == ("ddate", "0.2.2-3"):
        commands = [("linux /ram/bin/ddate 29 2 2024", "St. Tib's Day, 3190 YOLD\r\nExit 0"),
                    ("linux /ram/bin/ddate 29 2 2023", "Invalid date -- out of range\r\nExit 255"),
                    ("linux /ram/bin/ddate 1 1 2026", "Sweetmorn, Chaos 1, 3192 YOLD\r\nExit 0")]
    elif (name, version) == ("qprint", "1.1-1"):
        commands = [("write /ram/qp X=69lian=21", "OK"),
                    ("linux /ram/bin/qprint -d /ram/qp", "Xilian!\r\nExit 0"),
                    ("linux /ram/bin/qprint -e /ram/qp", "X=3D69lian=3D21=\r\nExit 0"),
                    ("cat /ram/qp", "X=69lian=21")]
    elif name == "depcheck":
        commands = [("linux /ram/bin/depcheck", "resolved 42\r\nExit 0")]
    elif name == "bitsample":
        commands = [("linux /ram/bin/bitsample", "3 28\r\nExit 0")]
    elif allow_unprobed:
        commands = []
    else:
        raise ValueError("no execution probe for this package")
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
    ])
    if (name, version) == ("urlencode", "1.6.0-1"):
        # Use an actual pipe so the unmodified program receives a finite stdin.
        transfer(IMAGE.with_name("PIPELINE.ELF").read_bytes(),
                 "ELF OK\r\nurlencode+1.6.0-1%0a\r\nExit 0", " pacman -Q urlencode | urlencode")
        cases.append(("cd /ram", "OK"))
    cases.extend([
        (f"pacman -R --noconfirm {name}", f"removed {name} {version}\r\nExit 0"),
        (f"ls /ram/bin/{name}", "Not found"),
        ("rm /ram/local.pkg.tar", "OK"),
        ("pacman -Q", "pacman 3.5.4-1\r\nExit 0"),
    ])
    boot(IMAGE.read_bytes(), tuple(cases), packets)
    if commands:
        print("XILIANOS AUTO AUR I386 PASS", name, version)
    else:
        print("XILIANOS AUTO INSTALL ONLY PASS", name, version)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--allow-unprobed", action="store_true")
    opts = parser.parse_args()
    run(opts.directory, allow_unprobed=opts.allow_unprobed)
