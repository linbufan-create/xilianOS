# SPDX-License-Identifier: GPL-3.0-only
"""Exercise ld-xos in the real XilianOS kernel under Unicorn, never on a board.

Run after scripts/package_dyn.py and an HD kernel build. GNU readelf locates
the fixture sections. Only the emulated UART receives modified ELF bytes.
"""
import argparse
from hashlib import sha256
from pathlib import Path
import re
from struct import pack, unpack_from
import subprocess
import sys
import tempfile

from boot_i386 import boot
from uart_elf import cases, packets, transfer

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import pacman_demo as pm


def sections(path):
    listing = subprocess.check_output(["readelf", "-SW", path], text=True)
    pattern = r"\[\s*\d+\]\s+(\.\S+)\s+\S+\s+(\w+)\s+(\w+)\s+(\w+)"
    return {name: (int(addr, 16), int(off, 16), int(size, 16))
            for name, addr, off, size in re.findall(pattern, listing)}


def word(data, pos):
    return unpack_from("<I", data, pos)[0]


def change(data, pos, value):
    raw = pack("<I", value) if isinstance(value, int) else value
    if not 0 <= pos <= len(data) - len(raw) or data[pos:pos+len(raw)] == raw:
        raise AssertionError(f"Invalid or ineffective fixture change at {pos:#x}")
    return data[:pos] + raw + data[pos+len(raw):]


def run(directory):
    names = ("ld-xos", "dyn", "libsum.so")
    kernel = (directory / "XilianOS.bin").read_bytes()
    images = {name: (directory / name).read_bytes() for name in names}
    for name, data in [("XilianOS.bin", kernel), *images.items()]:
        print(name, len(data), sha256(data).hexdigest())
    # The existing opaque-file carrier creates, rereads and verifies its
    # payload. Build it once per original, then change only its payload in RAM.
    carriers = {}
    with tempfile.TemporaryDirectory(dir=pm.BUILD, prefix="obj_dynamic_") as tmp:
        for name, data in images.items():
            path = Path(tmp) / (name + ".elf")
            pm.transport(path, data)
            carriers[name] = path.read_bytes()

    installed = {}
    checks = {}

    def stage(name, data):
        dest = "/ram/" + name
        if installed.get(name) == data:
            return
        if name in installed:
            cases.append(("rm " + dest, "OK"))
        installed[name] = data
        carrier = carriers[name].replace(images[name], data)
        transfer(carrier, "ELF OK\r\nSaved /ram/local.pkg.tar\r\nExit 0", " put")
        cases.extend([("cp /ram/local.pkg.tar " + dest, "OK"), ("rm /ram/local.pkg.tar", "OK")])

    def check(label, result, status=126, opens=2, arg="7"):
        checks[len(cases)] = (label, result, status, opens)
        reply = (result + "\r\n" if result else "") + f"Exit {status}"
        cases.append(("linux /ram/ld-xos /ram/dyn " + arg, reply))

    pie, lib = images["dyn"], images["libsum.so"]
    p, l = sections(directory / "dyn"), sections(directory / "libsum.so")
    invalid, dependency, relocation = ("ld-xos: invalid PIE", "ld-xos: invalid dependency",
                                       "ld-xos: relocation failed")
    stage("ld-xos", images["ld-xos"])
    stage("dyn", pie)
    check("missing library", dependency)
    stage("libsum.so", lib)
    check("PLT and GOT", "dynamic 42", 0)
    check("different argv", "dynamic 35", 0, arg="0")
    check("invalid digit", "", 2, arg="x")
    check("two digits", "", 2, arg="10")

    # The object export is the sole word in .rodata. Alter the DSO without
    # touching the PIE, interpreter or caller and check the computed sum.
    _, bias, size = l[".rodata"]
    if size != 4 or word(lib, bias) != 35:
        raise AssertionError("Expected the original bias object")
    stage("libsum.so", change(lib, bias, 51))
    check("replaced bias", "dynamic 58", 0)
    strings = l[".dynstr"][1]
    symbols = l[".dynsym"][1]
    function = next(pos for pos in range(symbols, symbols+l[".dynsym"][2], 16)
                    if lib.startswith(b"sum\0", strings + word(lib, pos)))
    for label, off, value, result in (
        ("bad library header", 0, b"!", dependency),
        ("bad SONAME", lib.index(b"libsum.so\0", strings), b"z", dependency),
        ("bad hash count", l[".hash"][1]+4, 257, dependency),
        ("missing object", lib.index(b"bias\0", strings), b"z", relocation),
        ("missing function", strings+word(lib, function), b"z", relocation),
        ("hidden function", function+13, b"\x02", relocation),
        ("function outside text", function+4, bias, relocation),
        ("oversize function", function+8, 0xffffffff, relocation),
    ):
        stage("libsum.so", change(lib, off, value))
        check(label, result)
    stage("libsum.so", lib)

    _, dynamic, length = p[".dynamic"]
    tags = {word(pie, pos): pos+4 for pos in range(dynamic, dynamic+length, 8)}
    needed = p[".dynstr"][1] + word(pie, tags[1])
    if not pie.startswith(b"libsum.so\0", needed):
        raise AssertionError("Expected DT_NEEDED libsum.so")
    ph = word(pie, 28)
    phnum = unpack_from("<H", pie, 44)[0]
    headers = range(ph, ph+32*phnum, 32)
    load, phdr, stack = (next(i for i in headers if word(pie, i) == kind)
                         for kind in (1, 6, 0x6474e551))

    def relocation_at(section, kind):
        _, start, size = p[section]
        pos, = (i for i in range(start, start+size, 8) if pie[i+4] == kind)
        return pos

    rel = relocation_at(".rel.dyn", 6)  # GLOB_DAT
    plt = relocation_at(".rel.plt", 7)  # JMP_SLOT
    relative = relocation_at(".rel.dyn", 8)
    # Elf32_Rel stores its addend at the target, not in the table.
    address = word(pie, relative)
    addend = next(off+address-va for va, off, size in p.values()
                  if va and va <= address <= va+size-4)
    relcount = tags[0x6ffffffa]
    if word(pie, relcount) != 1 or relative != p[".rel.dyn"][1]:
        raise AssertionError("Expected one leading R_386_RELATIVE")
    for label, off, value, result in (
        ("wrong ELF class", 4, b"\x02", invalid),
        ("bad program header offset", 28, 0xfffffffc, invalid),
        ("wrong PHDR address", phdr+8, ph+4, invalid),
        ("duplicate PHDR", stack, pie[phdr:phdr+32], invalid),
        ("entry outside text", 24, 8, invalid),
        ("oversize LOAD", load+20, 65537, invalid),
        ("LOAD filesz exceeds memsz", load+20, 1, invalid),
        ("writable executable LOAD", load+24, 7, invalid),
        ("bad interpreter", p[".interp"][1], b"x", invalid),
        ("bad symbol size", tags[11], 17, invalid),
        ("missing DT_NULL", tags[0]-4, 0x1234, invalid),
        ("truncated string table", tags[10], 4, invalid),
        ("out of range symbol table", tags[6], 0xfffffffc, invalid),
        ("invalid NEEDED offset", tags[1], 0xffffffff, dependency),
        ("relative dependency", needed, b"../", dependency),
        ("absolute dependency", needed, b"/", dependency),
        ("nested dependency", needed+3, b"/", dependency),
        ("invalid dependency name", needed+2, b"?", dependency),
        ("bad REL entry size", tags[19], 4, relocation),
        ("truncated PLT table", tags[2], 7, relocation),
        ("bad REL address", tags[17], 0xfffffffc, relocation),
        ("RELCOUNT includes GLOB_DAT", relcount, 2, relocation),
        ("RELCOUNT exceeds table", relcount, 3, relocation),
        ("invalid RELATIVE addend", addend, 0xffffffff, relocation),
        ("RELATIVE with symbol", relative+4, 0x108, relocation),
        ("unknown relocation", rel+4, b"\x01", relocation),
        ("wrong PLT type", plt+4, b"\x06", relocation),
        ("bad symbol index", plt+4, 0xffffff07, relocation),
        ("read-only target", rel, 4, relocation),
        ("dynamic table target", rel, p[".dynamic"][0], relocation),
        ("unaligned target", rel, word(pie, rel)+1, relocation),
        ("overflowing target", plt, 0xfffffffc, relocation),
        ("duplicate target", plt, word(pie, rel), relocation),
    ):
        stage("dyn", change(pie, off, value))
        check(label, result, opens=2 if result == relocation else 1)
    stage("dyn", pie)
    check("clean reload", "dynamic 42", 0)

    calls = []
    boot(kernel, tuple(cases), packets, syscalls=calls)
    for index, (label, result, status, opens) in checks.items():
        trace = [(nr, a) for i, nr, a, _ in calls if i == index]
        numbers = [nr for nr, _ in trace]
        files = opens - (label == "missing library")
        writes = [2 if status == 126 else 1] if result else []
        if (numbers.count(5) != opens or numbers.count(6) != files or
                numbers.count(19) != 2*files or numbers.count(3) < files or
                [a for nr, a in trace if nr == 4] != writes or
                [a for nr, a in trace if nr in (1, 252)] != [status]):
            raise AssertionError((label, trace))
        print("ok", label, repr(result), "opens", opens, "exit", status)
    print("XILIANOS DYNAMIC I386 PASS", len(checks))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("build", nargs="?", type=Path, default=pm.BUILD)
    run(parser.parse_args().build)
