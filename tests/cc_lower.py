# SPDX-License-Identifier: GPL-3.0-only
"""Compare Clang's i386 instructions with the xos_cc compact expansions."""
from collections import Counter
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

import unicorn as uc
from unicorn import x86_const as x86

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from xos_cc import BUILD, TARGET, lower


REGS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")
IDS = [getattr(x86, "UC_X86_REG_" + name.upper()) for name in (*REGS, "esp")]
SLOT, CODE, DATA, STACK = 64, 0x100000, 0x200000, 0x300000
PATTERN = bytes(range(256)) * 16


def assemble(work, source):
    obj, raw = work / "ops.o", work / "ops.bin"
    subprocess.run(["clang", *TARGET, "-x", "assembler", "-c", "-", "-o", obj],
                   input=source.encode("ascii"), check=True)
    subprocess.run(["objcopy", "-O", "binary", "-j", ".text", obj, raw], check=True)
    return raw.read_bytes()


def main():
    indices = [f"%{r}" for r in REGS] + ["$0", "$1", "$31", "$32", "$255"]
    bits = [f"btl {i}, %{r}" for i in indices for r in REGS]
    copies = [f"rep;movs{s} (%esi), %es:(%edi)" for s in "bwl"]
    fills = [f"rep stos{s} %{a}, %es:(%edi)" for s, a in zip("bwl", ("al", "ax", "eax"))]
    operands = [f"%{r}" for r in REGS] + ["4(%eax)", "(%edi,%ecx,4)", "4(%esp)"]
    scans = [f"{op}l {src}, %{dst}" for op in ("bsf", "bsr") for src in operands for dst in REGS]
    ops = bits + copies + fills + scans
    # Inline assembly must survive byte-for-byte, even for canonical opcodes.
    inline = "\t#APP\n\t" + "\n\t".join(ops) + "\n\t#NO_APP\n"
    counts = Counter()
    source = inline + "".join(f".balign {SLOT}\n\t{op} # test\n\thlt\n" for op in ops)
    compact = lower(source, counts)
    expected = {"bt": len(bits), "rep-movs": 3, "rep-stos": 3,
                "bsf": len(scans) // 2, "bsr": len(scans) // 2}
    if not compact.startswith(inline) or counts != expected:
        raise AssertionError(counts)
    cpu = uc.Uc(uc.UC_ARCH_X86, uc.UC_MODE_32)
    cpu.mem_map(CODE, 0x8000)
    cpu.mem_map(DATA, 4096)
    cpu.mem_map(STACK, 4096)
    BUILD.mkdir(exist_ok=True)
    with TemporaryDirectory(prefix="obj_cc_lower_", dir=BUILD) as temp:
        for start, asm in ((CODE, source), (CODE + 0x4000, compact)):
            cpu.mem_write(start, assemble(Path(temp), ".text\n" + asm[len(inline):]))

    def execute(pc, values, flags):
        cpu.mem_write(DATA, PATTERN)
        for reg, value in zip(IDS, [*values, STACK + 4080]):
            cpu.reg_write(reg, value)
        cpu.reg_write(x86.UC_X86_REG_EFLAGS, flags | 2)
        cpu.emu_start(pc, pc + SLOT, count=512)
        end = cpu.reg_read(x86.UC_X86_REG_EIP)
        if not pc < end < pc + SLOT or cpu.mem_read(end - 1, 1) != b"\xf4":
            raise AssertionError(f"Did not halt in slot {pc:#x}")
        return [cpu.reg_read(r) for r in IDS], cpu.reg_read(x86.UC_X86_REG_EFLAGS), cpu.mem_read(DATA, 4096)

    def compare(i, values, flags):
        pc = CODE + i * SLOT
        before, old, data = execute(pc, values, flags)
        after, new, result = execute(pc + 0x4000, values, flags)
        # BT defines CF and preserves ZF. String operations preserve all flags.
        mask = 0x41 if i < len(bits) else 0xffffffff
        if ops[i] in scans:
            mask = 0x40
        if before != after or (old ^ new) & mask or data != result:
            raise AssertionError((ops[i], values, flags, before, after, old, new))

    for i in range(len(bits)):
        index, base = divmod(i, len(REGS))
        for n, value in enumerate((0, 1, 31, 32, 63, 0x80000000, 0xffffffff)):
            regs = [0x31415920 + j for j in range(len(REGS))]
            regs[base] = 0x80000001 if n % 2 else 0x7ffffffe
            if index < len(REGS):
                regs[index] = value
            for flags in (0, 1, 0x40, 0x41):
                compare(i, regs, flags)
    # The C ABI requires DF clear. Test forward overlap in both directions,
    # unaligned operands and unmapped pointers when the count is zero.
    for i in range(len(bits), len(ops) - len(scans)):
        for count in (0, 1, 2, 17):
            src = DATA + 513 if count else 0
            for delta in (0, 1, -3, 129):
                regs = [0x89abcdef, 23, count, 42, src, src + delta if count else 0, 17]
                for flags in (0, 0x8d5):
                    compare(i, regs, flags)
    for i, op in enumerate(scans, len(ops) - len(scans)):
        for value in (0, 1, 2, 0x80000000, 0x122400, 0xffffffff):
            regs = [value] * len(REGS)
            if "(" in op:
                regs[0], regs[2], regs[5] = DATA, 1, DATA
                cpu.mem_write(STACK + 4084, value.to_bytes(4, "little"))
            for flags in (0, 0x8d5):
                compare(i, regs, flags)
    print("XILIANOS CC LOWER PASS")


if __name__ == "__main__":
    main()
