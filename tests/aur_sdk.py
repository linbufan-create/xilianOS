# SPDX-License-Identifier: GPL-3.0-only
"""Exercise the TinyCC guest SDK with a native probe and trusted AUR sources."""
import argparse
from pathlib import Path
import sys
import tempfile

from boot_i386 import IMAGE, boot
from uart_elf import cases, packets, transfer

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "ports/aur/client"))
import build as client
from aur_source import source_archive


PROBES = {
    "sdk": ("main.c", "sample", "SDK 123 07"),
    "hexd": ("hexd.c", "-p -w 4 /ram/test", "    0000  58 4f 53 21  XOS!"),
    "xdump": ("xdump.c", "-w 4 /ram/test", "00000000  58 4f  53 21  |XOS!|\r\n00000004"),
    "rot13": ("rot13.c", "XilianOS", "KvyvnaBF "),
    "ddate": ("ddate.c", "1 1 2026", "Sweetmorn, Chaos 1, 3192 YOLD"),
    "minised": ("sedcomp.c sedexec.c", "s/XOS/OS/g /ram/test", "OS!"),
    "qprint": ("qprint.c getopt.c", "-d /ram/qp", "Xilian!"),
    "urlencode": ("-I/ram/src/urlencode src/main.c", "", "SDK+123+07%0a"),
}


def run(work, stage, sources):
    packages = [("sdk", b"pkgbase = sdk\npkgname = sdk\npkgver = 1\npkgrel = 1\n"
                 b"pkgdesc = TinyCC SDK probe\nlicense = GPL3\n",
                 source_archive({"main.c": Path(__file__).with_suffix(".c").read_bytes()}))]
    for source in sources:
        packages.extend(client.checked_packages(source.resolve(strict=True)))
    for name, _, _ in packages:
        if name not in PROBES:
            raise ValueError("missing SDK probe for " + name)
    client.client(work)
    client.courier(work, packages)
    sdk = stage.read_bytes()
    cases.append(("write /ram/xlib.o keep", "OK"))
    transfer(sdk, "ELF OK\r\nCannot create /ram/xlib.o\r\nExit 1")
    cases.extend([("cat /ram/xlib.o", "keep"), ("rm /ram/xlib.o", "OK")])
    transfer(sdk, "ELF OK\r\nTinyCC SDK ready\r\nExit 0")
    transfer((work / "stage.elf").read_bytes(), "ELF OK\r\nStaged /ram/xaur and /ram/aur\r\nExit 0")
    cases.append(("write /ram/test XOS!", "OK"))
    present = {name for name, _, _ in packages}
    if "qprint" in present:
        cases.append(("write /ram/qp X=69lian=21", "OK"))
    for name, _, _ in packages:
        unit, args, reply = PROBES[name]
        path = "/ram/src/" + name
        output = "/ram/probe" if name == "sdk" and "urlencode" in present else "/ram/out"
        cases.extend([
            (f"linux /ram/xaur extract {name}", f"Extracted {path}\r\nExit 0"),
            # These fixtures are independent. Release each consumed input
            # in the fresh guest so the full corpus fits the 64-node RAMFS.
            (f"rm /ram/aur/{name}/src.tar.gz", "OK"),
            (f"rm /ram/aur/{name}/.SRCINFO", "OK"),
            (f"cd {path}", "OK"),
            (f"linux /ram/xtcc {output} {unit}", "Linked ELF32\r\nExit 0"),
        ])
        if name == "urlencode":
            # A finite stream from the previously built probe allows EOF.
            transfer(IMAGE.with_name("PIPELINE.ELF").read_bytes(), "ELF OK\r\n" + reply + "\r\nExit 0",
                     " /ram/probe sample | /ram/out")
            cases.append(("rm /ram/probe", "OK"))
        else:
            cases.append((f"linux {output} {args}", reply + "\r\nExit 0"))
        if output == "/ram/out":
            cases.append(("rm /ram/out", "OK"))
    boot(IMAGE.read_bytes(), tuple(cases), packets, gs_tls=True, timeout_us=60_000_000)
    print("XILIANOS TINYCC SDK PASS", *(name for name, _, _ in packages))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sdk", type=Path, default=ROOT / "build/tinycc/stage.elf")
    parser.add_argument("sources", nargs="*", type=Path, help="trusted --auto output directories")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(dir=ROOT / "build", prefix="obj_sdk_test_") as tmp:
        run(Path(tmp), args.sdk, args.sources)
