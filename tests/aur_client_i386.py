# SPDX-License-Identifier: GPL-3.0-only
"""Run the native offline client against RAMFS, including rollback and bad inputs."""
import argparse
from random import Random
from gzip import compress
from io import BytesIO
from pathlib import Path
import sys
import tarfile
import tempfile
from unittest.mock import patch

import boot_i386
from boot_i386 import IMAGE, x86
from uart_elf import cases, packets, transfer

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "ports/aur/client"))
import build as client
from aur_source import source_archive


def malformed(path, link=False):
    out = BytesIO()
    with tarfile.open(mode="w", fileobj=out, format=tarfile.USTAR_FORMAT) as tar:
        item = tarfile.TarInfo(path)
        if link:
            item.type = tarfile.SYMTYPE
            item.linkname = "/ram/owned"
        tar.addfile(item)
    return compress(out.getvalue(), mtime=0)


def records():
    # 507 data blocks, one answer.h block, two headers and two end blocks
    # fill the guest's 256 KiB buffer. Keep enough entropy for multiple reads.
    data = Random(42).randbytes(8192).ljust(507 * 512, b"\0")
    archive = source_archive({"headers/answer.h": b"#define ANSWER 42",
                              "data.bin": data})
    if len(archive) <= 4096:
        raise AssertionError("expected multiple XilianOS reads")
    bad = bytearray(archive)
    bad[-8] ^= 1
    for name, deps, content in (
            ("demo", ["libcalc>=2.9", "libseed=2.10-1"], source_archive({"main.c": b"demo source"})),
            ("libcalc", ["libseed<3"], source_archive({"calc.c": b"calc source"})),
            ("libseed", ["glibc"], archive),
            ("cycle", ["other"], archive),
            ("other", ["cycle"], archive),
            ("missing", ["absent"], archive),
            ("conflict", ["libcalc", "libseed>=2.11"], archive),
            ("crc", ["libseed"], bytes(bad)),
            ("path", [], malformed("../../escape")),
            ("symlink", [], malformed("a", True)),
            ("excess", [], compress(bytes(256 * 1024 + 1), mtime=0))):
        info = [f"pkgbase = {name}", "pkgver = 2.10", "pkgrel = 1", "pkgdesc = Local test",
                "arch = any", "license = MIT", f"pkgname = {name}"]
        info.extend("depends = " + dep for dep in deps)
        yield name, ("\n".join(info) + "\n").encode("ascii"), content


def command(args, output, status=0):
    result = output.replace("\n", "\r\n") + f"\r\nExit {status}"
    cases.append(("linux /ram/xaur " + args, result))


def run(work, rot13):
    data = list(records())
    if rot13:
        data.extend(client.checked_packages(rot13))
    client.courier(work, data)
    stage = (work / "stage.elf").read_bytes()
    transfer(stage, "ELF OK\r\nStaged /ram/xaur and /ram/aur\r\nExit 0")
    transfer(stage, "ELF OK\r\nCannot stage: /ram/xaur\r\nExit 1")
    command("list", "\n".join(sorted(name for name, _, _ in data)))
    command("info demo", "demo 2.10-1\nLocal test\ndepends libcalc>=2.9\ndepends libseed=2.10-1")
    command("resolve demo", "libseed\nlibcalc\ndemo")
    command("resolve cycle", "Dependency cycle: cycle", 1)
    command("resolve missing", "Missing or invalid metadata: absent", 1)
    command("resolve conflict", "Unsatisfied: libseed>=2.11 (have 2.10-1)", 1)
    command("extract ../demo", "Usage: xaur list | info BASE | resolve BASE | extract BASE | -S BASE", 2)
    for name in ("crc", "path", "symlink", "excess"):
        command("extract " + name, "Invalid source archive: " + name, 1)
        cases.append(("ls /ram/src", "Not found"))
    cases.append(("ls /ram/escape", "Not found"))
    command("extract demo", "Extracted /ram/src/libseed\nExtracted /ram/src/libcalc\nExtracted /ram/src/demo")
    command("extract demo", "Output unavailable: libseed", 1)
    cases.extend([("cat /ram/src/demo/main.c", "demo source"),
                  ("cat /ram/src/libcalc/calc.c", "calc source"),
                  ("cat /ram/src/libseed/headers/answer.h", "#define ANSWER 42")])
    observed = []
    expected = []
    if rot13:
        expected.append((rot13 / "inputs/rot13.c").read_bytes())
        here = len(cases)
        command("extract rot13", "Extracted /ram/src/rot13")

    original = boot_i386.enter_gate

    def observe(cpu, vector, vectors):
        if (expected and len(vectors) - 1 == here and vector == 0x80
                and cpu.reg_read(x86.UC_X86_REG_EAX) == 4 and cpu.reg_read(x86.UC_X86_REG_EBX) >= 3):
            n = cpu.reg_read(x86.UC_X86_REG_EDX)
            observed.append(bytes(cpu.mem_read(cpu.reg_read(x86.UC_X86_REG_ECX), n)))
        original(cpu, vector, vectors)

    with patch.object(boot_i386, "enter_gate", observe):
        boot_i386.boot(IMAGE.read_bytes(), tuple(cases), packets)
    if expected != observed:
        raise AssertionError("source bytes changed on guest extraction")
    print("XILIANOS OFFLINE AUR CLIENT PASS", len(data), "packages")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rot13", type=Path, help="also extract a trusted xaur --auto rot13 result")
    opts = parser.parse_args()
    with tempfile.TemporaryDirectory(dir=ROOT / "build", prefix="obj_test_xaur_") as tmp:
        client.client(Path(tmp))
        run(Path(tmp), opts.rot13.resolve(strict=True) if opts.rot13 else None)
