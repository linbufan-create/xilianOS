# SPDX-License-Identifier: GPL-3.0-only
"""Exercise a built flat kernel, its UART shell and its embedded ELF32 probes.

Run python tests/boot_i386.py [path/to/XilianOS.bin] with Unicorn 2.1.4.
The host supplies flat segments, serial bytes and same-level interrupt entry.
The guest runs LIDT, the installed handlers, syscall code and IRETD. This
checks guest software only. Optional device models have no FPGA timing.
"""
from collections import deque
from hashlib import sha256
from pathlib import Path
import argparse
import struct

try:
    import unicorn as uc
    from unicorn import x86_const as x86
except ModuleNotFoundError as exc:
    raise SystemExit("This optional test needs the Python unicorn package (tested with 2.1.4).") from exc


IMAGE = Path(__file__).resolve().parents[1] / "build/XilianOS.bin"
ENTRY, RAM_END = 0x2000, 0x800000
PROMPT = b"\x1exos> "
SMOKE = (
    ("info", "XilianOS 0.3-dev | Xilian-32 | Tang Nano 20K | 8 MiB SDRAM"),
    ("mkdir /ram/d", "OK"),
    ("write /ram/d/f Hi", "OK"),
    ("ls /ram/d", "2 f"),
    ("cat /ram/d/f", "Hi"),
    ("rm /ram/d/f", "OK"),
    ("rmdir /ram/d", "OK"),
    ("run :int80", "INT 80h OK\r\nstderr\r\nbrk OK\r\nExit 42"),
    ("run :idt", "IDT OK: INT3 INTO 80 81 FF\r\nExit 0"),
    ("linux :abi", "i386 stack envp auxv regs errno OK\r\nExit 37"),
    ("linux :files /ram", "i386 files OK\r\nExit 0"),
    ("linux :memory /ram", "i386 memory OK\r\nExit 0"),
    ("ls /ram", "(empty)"),
)
CWD = (
    ("pwd", "/sd"),
    ("cd /ram", "OK"),
    ("mkdir work", "OK"),
    ("cd work", "OK"),
    ("write log hello", "OK"),
    ("cat ./log", "hello"),
    ("cd log/..", "Not a directory"),
    ("cd missing/..", "Not found"),
    ("pwd", "/ram/work"),
    ("cp log ./copy", "OK"),
    ("append copy !", "OK"),
    ("cat copy", "hello!"),
    ("cat log", "hello"),
    ("rm copy", "OK"),
    ("rm log", "OK"),
    ("ls", "(empty)"),
    ("rmdir /ram//work/", "Busy"),
    ("rmdir .", "Invalid path"),
    ("cd /dev", "OK"),
    ("cat console", "Access denied"),
    ("cd -", "/ram/work"),
    ("cd ..", "OK"),
    ("pwd", "/ram"),
    ("rmdir work", "OK"),
    ("linux :cwd /ram", "i386 cwd OK\r\nExit 0"),
    ("pwd", "/ram"),
    ("ls", "(empty)"),
    ("cd /../../", "OK"),
    ("pwd", "/"),
    ("cd", "OK"),
    ("pwd", "/ram"),
)

PACKAGES = (
    ("xpm -Q", "Not installed"),
    ("xpm -Ss unam", "uname 1-1  Show system and machine information"),
    ("xpm -S ../uname", "No matching package"),
    ("xpm -S echo id", "No matching package"),
    ("uname", "Install with xpm -S uname"),
    ("xpm -S uname", "Installed /ram/bin/uname"),
    ("xpm -S uname", "Already installed"),
    ("xpm -Ss uname", "uname 1-1 [installed]  Show system and machine information"),
    ("uname -a", "XilianOS xilian 0.3-dev Xilian-32 i386\r\nExit 0"),
    ("linux /ram/bin/uname -m", "i386\r\nExit 0"),
    ("uname -r", "0.3-dev\r\nExit 0"),
    ("xpm -S echo", "Installed /ram/bin/echo"),
    ('echo "hello world" Cyrene', "hello world Cyrene\r\nExit 0"),
    ("xpm -S id", "Installed /ram/bin/id"),
    ("id", "uid=1000 gid=1000\r\nExit 0"),
    ("id -u", "1000\r\nExit 0"),
    ("id -g", "1000\r\nExit 0"),
    ("xpm -S wc", "Installed /ram/bin/wc"),
    ("xpm -Q", "echo 1-1\r\nid 1-1\r\nuname 1-1\r\nwc 1-1"),
    ("write note hello world", "OK"),
    ("wc note", "0 2 11 note\r\nExit 0"),
    ("wc -c ./note", "11 ./note\r\nExit 0"),
    ("wc -w /ram/note", "2 /ram/note\r\nExit 0"),
    ("wc -l note", "0 note\r\nExit 0"),
    ("wc .", "wc: regular file required\r\nExit 1"),
    ("wc", "Usage: wc [-l|-w|-c] FILE\r\nExit 2"),
    ("rm note", "OK"),
    ("xpm -R wc", "Removed"),
    ("xpm -R uname", "Removed"),
    ("xpm -Q uname", "Not installed"),
    ("rm bin/id", "OK"),
    # An existing file is never overwritten, executed or removed by xpm.
    ("write bin/id original", "OK"),
    ("xpm -S id", "File exists, not managed"),
    ("id", "Install with xpm -S id"),
    ("xpm -R id", "Not installed"),
    ("cat bin/id", "original"),
    ("rm bin/id", "OK"),
    ("xpm -S id", "Installed /ram/bin/id"),
    ("write bin/id truncated", "OK"),
    ("xpm -R id", "Not installed"),
    ("cat bin/id", "truncated"),
    ("rm bin/id", "OK"),
    ("append bin/echo changed", "OK"),
    ("echo", "Install with xpm -S echo"),
    ("xpm -Q", "Not installed"),
    ("xpm -R echo", "Not installed"),
    ("rm bin/echo", "OK"),
    ("rmdir bin", "OK"),
)

# tests/board.ps1 -BuildOnly links the production FAT reader with a
# synthetic partition. Include an stdin line in the native libc test.
FAT = (
    ("cd /sd", "OK"),
    ("xpm -S wc", "Installed /ram/bin/wc"),
    ("wc -c MESSAGE.TXT", "524 MESSAGE.TXT\r\nExit 0"),
    ("wc MESSAGE.TXT", "1 3 524 MESSAGE.TXT\r\nExit 0"),
    ("wc broken.txt", "wc: read failed\r\nExit 1"),
    ("xpm -R wc", "Removed"),
    ("rmdir /ram/bin", "OK"),
    ("run ./HELLO.ELF fixture", "Hello from ELF32 fixture\r\nExit 0"),
    ("cp hello.elf /ram/app", "OK"),
    ("cd /ram", "OK"),
    ("run app RAMFS", "Hello from ELF32 RAMFS\r\nExit 0"),
    ("rm app", "OK"),
    ("linux :files /sd fixture", "i386 FAT32 OK\r\nExit 0"),
    ("run ../sd/libtest.elf\rlibc input",
     "VFS RAMFS PASS\r\n\x1eread> stdin libc input\r\nLIBC PASS\r\nExit 0"),
    ("cat persist", "across launches"),
    ("rm persist", "OK"),
    ("cd -", "/sd"),
    ("write hello.elf changed", "Read-only filesystem"),
    ("cat ./message.txt", "A" * 511 + "\r\nxos> ?hello"),
)


def enter_gate(cpu, vector, vectors):
    # Unicorn reports the vector and the return EIP. Use the descriptor
    # written by the guest rather than assuming a handler address.
    _, base, limit, _ = cpu.reg_read(x86.UC_X86_REG_IDTR)
    if vector not in (3, 4, 0x80, 0x81, 0xff) or vector * 8 + 7 > limit:
        raise AssertionError(f"Unexpected interrupt {vector:#x}, IDTR {base:#x}/{limit:#x}")
    gate = cpu.mem_read(base + vector * 8, 8)
    low, cs, attr, high = struct.unpack("<HHHH", gate)
    if cs != 8 or attr not in (0x8e00, 0x8f00):
        raise AssertionError(f"Invalid gate {vector:#x} {gate.hex()}")
    flags = cpu.reg_read(x86.UC_X86_REG_EFLAGS)
    esp = cpu.reg_read(x86.UC_X86_REG_ESP) - 12
    cpu.mem_write(esp, struct.pack("<III", cpu.reg_read(x86.UC_X86_REG_EIP), cs, flags))
    cpu.reg_write(x86.UC_X86_REG_ESP, esp)
    cpu.reg_write(x86.UC_X86_REG_EFLAGS, flags & ~(0x100 | (0x200 if attr == 0x8e00 else 0)))
    cpu.reg_write(x86.UC_X86_REG_EIP, high << 16 | low)
    vectors[-1].add(vector)


def boot(image, cases, packets=None, *, video=None, syscalls=None, com2=None,
         gs_tls=False, timeout_us=10_000_000, sd=None, boot_output=b""):
    cpu = uc.Uc(uc.UC_ARCH_X86, uc.UC_MODE_32)
    cpu.mem_map(0, RAM_END)
    cpu.mem_write(ENTRY, image)
    # Synthetic flat code and data descriptors allow native IRETD.
    cpu.mem_write(0x1000, struct.pack("<QQQ", 0, 0x00cf9a000000ffff, 0x00cf92000000ffff))
    cpu.reg_write(x86.UC_X86_REG_GDTR, (0, 0x1000, 55 if gs_tls else 23, 0))
    tls_base = bytearray(3)
    for reg in (x86.UC_X86_REG_DS, x86.UC_X86_REG_ES, x86.UC_X86_REG_SS):
        cpu.reg_write(reg, 16)
    cpu.reg_write(x86.UC_X86_REG_CS, 8)
    cpu.reg_write(x86.UC_X86_REG_ESP, RAM_END)
    cases = cases + (("halt", "Returning to ROM"),)
    packets = packets or {}
    rx = deque("".join(cmd + "\r" + packets.get(i, "")
                       for i, (cmd, _) in enumerate(cases)).encode("ascii"))
    tx = bytearray()
    vectors = []

    def read_port(cpu, port, size, _):
        if com2 is not None and 0x2f8 <= port <= 0x2ff and size == 1:
            return com2.read(port - 0x2f8)
        if port == 0x3f8:
            value = rx.popleft()
            if value == 13 and not tx.endswith(b"\x1eread> "):
                vectors.append(set())
            return value
        if video is not None and 0x3d0 <= port <= 0x3df and size == 1:
            return video.read(port)
        if sd is not None and 0x90 <= port <= 0x97 and size == 1:
            return sd.read(port)
        # COM1, INT 80h and LIDT present. GS, SD and video are opt-in.
        return {0x3fd: 0x20 | bool(rx), 0x99: 0x80, 0x9a: 1, 0xb0: 0x67 if gs_tls else 255, 0x3d0: 255, 0x90: 255}[port]

    def write_port(cpu, port, size, value, _):
        if com2 is not None and 0x2f8 <= port <= 0x2ff and size == 1:
            com2.write(port - 0x2f8, value)
            return
        if video is not None and 0x3d0 <= port <= 0x3df and size == 1:
            video.write(port, value)
            return
        if sd is not None and 0x90 <= port <= 0x97 and size == 1:
            sd.write(port, value)
            return
        if gs_tls and size == 1 and 0xb1 <= port <= 0xb4:
            # Mirror compact_tls.c's three address bytes and GS slot 6.
            if port != 0xb4:
                tls_base[port - 0xb1] = value
            elif value == 0:
                cpu.reg_write(x86.UC_X86_REG_GS, 0)
                cpu.mem_write(0x1030, bytes(8))
            elif value == 1:
                base = int.from_bytes(tls_base, "little")
                cpu.mem_write(0x1030, struct.pack("<Q", 0x00cff2000000ffff | (base << 16)))
            else:
                raise AssertionError(f"Unexpected GS commit {value}")
            return
        if port != 0x3f8 or size != 1:
            raise AssertionError(f"Unexpected OUT {port:#x}/{size}")
        tx.append(value)
        if video is not None and value == PROMPT[-1] and tx.endswith(PROMPT):
            video.prompt()

    cpu.hook_add(uc.UC_HOOK_INSN, read_port, None, 1, 0, x86.UC_X86_INS_IN)
    cpu.hook_add(uc.UC_HOOK_INSN, write_port, None, 1, 0, x86.UC_X86_INS_OUT)
    def observe_gate(cpu, vector, entries):
        # Capture the command index, syscall number and first two arguments
        # before the guest's own interrupt handler consumes the registers.
        if vector == 0x80:
            syscalls.append((len(entries)-1, cpu.reg_read(x86.UC_X86_REG_EAX),
                             cpu.reg_read(x86.UC_X86_REG_EBX), cpu.reg_read(x86.UC_X86_REG_ECX)))
        enter_gate(cpu, vector, entries)

    cpu.hook_add(uc.UC_HOOK_INTR, enter_gate if syscalls is None else observe_gate, vectors)
    cpu.emu_start(ENTRY, RAM_END, timeout=timeout_us)
    pc = cpu.reg_read(x86.UC_X86_REG_EIP)
    if rx or cpu.query(uc.UC_QUERY_TIMEOUT) or cpu.mem_read(pc - 1, 1) != b"\xf4":
        raise AssertionError(f"Kernel did not finish at HLT, EIP={pc:#x}, UART tail={tx[-120:]!r}")
    banner, *replies = tx.split(PROMPT)
    if banner != b"XilianOS 0.3-dev\r\nType help for commands.\r\n" + boot_output:
        raise AssertionError(f"Unexpected boot banner {banner!r}")
    if len(replies) != len(cases) or len(vectors) != len(cases):
        raise AssertionError(f"Expected {len(cases)} commands, saw {len(vectors)} and {len(replies)} replies")
    for i, ((cmd, expected), reply, seen) in enumerate(zip(cases, replies, vectors)):
        if reply != b"\r\n" + expected.encode("ascii") + b"\r\n":
            raise AssertionError(f"{cmd!r} expected {expected!r}, got {reply!r}")
        tool = (cmd.split()[0] in ("uname", "echo", "id", "wc", "pacman", "xaur") or
                cmd == "ui launch") and "Exit " in expected
        if cmd.startswith("ui ") and not tool and seen:
            raise AssertionError(f"Unexpected interrupt during desktop navigation: {cmd!r} {seen}")
        if i in packets and "Exit " not in expected:
            if seen:
                raise AssertionError(f"Rejected ELF used interrupts {seen}")
        elif (tool or cmd.startswith(("linux ", "run :int80"))) and 0x80 not in seen:
            raise AssertionError(f"{cmd!r} did not use INT 80h")
        if cmd == "run :idt" and seen != {3, 4, 0x80, 0x81, 0xff}:
            raise AssertionError(f"Unexpected IDT vectors {seen}")
        print("ok", cmd.split("\r")[0])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fixture", action="store_true", help="Exercise the synthetic FAT32 build")
    parser.add_argument("--shell-only", action="store_true", help="Test the catalog-free legacy kernel")
    parser.add_argument("kernel", nargs="?", type=Path)
    args = parser.parse_args()
    default = IMAGE.with_name("fixture.bin") if args.fixture else IMAGE
    image = (args.kernel or default).read_bytes()
    print("Kernel", len(image), sha256(image).hexdigest(), "Unicorn", uc.__version__)
    packages = (("xpm", "Unknown command"),) if args.shell_only else PACKAGES
    boot(image, SMOKE + CWD + packages + (FAT if args.fixture else ()))
    print("XILIANOS I386 BOOT PASS")
