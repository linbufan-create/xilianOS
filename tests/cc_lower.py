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
SLOT, CODE, DATA, STACK = 128, 0x100000, 0x200000, 0x300000
PATTERN = bytes(range(256)) * 16


def assemble(work, source):
    obj, raw = work / "ops.o", work / "ops.bin"
    subprocess.run(["clang", *TARGET, "-x", "assembler", "-c", "-", "-o", obj],
                   input=source.encode("ascii"), check=True)
    subprocess.run(["objcopy", "-O", "binary", "-j", ".text", obj, raw], check=True)
    return raw.read_bytes()


def main():
    indices = [f"%{r}" for r in REGS] + ["$0", "$1", "$31", "$32", "$255"]
    bits = [f"{op}l {i}, %{r}" for op in ("bt", "bts", "btr", "btc") for i in indices for r in REGS]
    copies = [f"rep;movs{s} (%esi), %es:(%edi)" for s in "bwl"]
    fills = [f"rep stos{s} %{a}, %es:(%edi)" for s, a in zip("bwl", ("al", "ax", "eax"))]
    operands = [f"%{r}" for r in REGS] + ["4(%eax)", "(%edi,%ecx,4)", "4(%esp)"]
    scans = [f"{op}l {src}, %{dst}" for op in ("bsf", "bsr") for src in operands for dst in REGS]
    swaps = [f"bswapl %{dst}" for dst in REGS]
    counts_in = ["%cl", "$0", "$1", "$2", "$31", "$32", "$33", "$255"]
    doubles = [f"{op}l {n}, %{src}, %{dst}" for op in ("shld", "shrd") for n in counts_in
               for src in REGS for dst in REGS]
    memory_bits = [f"btl ${i}, {src}" for i in (0, 1, 8, 9, 31, 32, 255)
                   for src in ("-24(%ebp)", "4(%esp)", "(%eax,%ecx,4)")]
    ops = bits + copies + fills + scans + swaps + memory_bits + doubles
    # Inline assembly must survive byte-for-byte, even for canonical opcodes.
    inline = "\t#APP\n\t" + "\n\t".join(ops) + "\n\t#NO_APP\n"
    counts = Counter()
    source = inline + "".join(f".balign {SLOT}\n\t{op} # test\n\thlt\n" for op in ops)
    compact = lower(source, counts)
    expected = {op: len(bits) // 4 for op in ("bt", "bts", "btr", "btc")}
    expected.update({"bt-mem": len(memory_bits), "rep-movs": 3, "rep-stos": 3, "bswap": len(swaps),
                     "bsf": len(scans) // 2, "bsr": len(scans) // 2,
                     "shld": len(doubles) // 2, "shrd": len(doubles) // 2})
    if not compact.startswith(inline) or counts != expected:
        raise AssertionError(counts)
    cpu = uc.Uc(uc.UC_ARCH_X86, uc.UC_MODE_32)
    span = (len(ops) * SLOT + 4095) & ~4095
    cpu.mem_map(CODE, span * 2)
    cpu.mem_map(DATA, 4096)
    cpu.mem_map(STACK, 4096)
    BUILD.mkdir(exist_ok=True)
    with TemporaryDirectory(prefix="obj_cc_lower_", dir=BUILD) as temp:
        for start, asm in ((CODE, source), (CODE + span, compact)):
            assembled = assemble(Path(temp), ".text\n" + asm[len(inline):])
            if len(assembled) > len(ops) * SLOT:
                raise AssertionError("operation exceeds a comparison slot")
            cpu.mem_write(start, assembled)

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

    def compare(i, values, flags, mask=0xffffffff):
        pc = CODE + i * SLOT
        before, old, data = execute(pc, values, flags)
        after, new, result = execute(pc + span, values, flags)
        if before != after or (old ^ new) & mask or data != result:
            raise AssertionError((ops[i], values, flags, before, after, old, new))

    for i in range(len(bits)):
        index, base = divmod(i % (len(bits) // 4), len(REGS))
        for n, value in enumerate((0, 1, 31, 32, 63, 0x80000000, 0xffffffff)):
            regs = [0x31415920 + j for j in range(len(REGS))]
            regs[base] = 0x80000001 if n % 2 else 0x7ffffffe
            if index < len(REGS):
                regs[index] = value
            for flags in (0, 1, 0x40, 0x41):
                compare(i, regs, flags, 0x41)  # Old bit in CF and unmodified ZF.
    # The C ABI requires DF clear. Test forward overlap in both directions,
    # unaligned operands and unmapped pointers when the count is zero.
    first_scan = len(bits) + len(copies) + len(fills)
    for i in range(len(bits), first_scan):
        for count in (0, 1, 2, 17):
            src = DATA + 513 if count else 0
            for delta in (0, 1, -3, 129):
                regs = [0x89abcdef, 23, count, 42, src, src + delta if count else 0, 17]
                for flags in (0, 0x8d5):
                    compare(i, regs, flags)
    for i, op in enumerate(scans, first_scan):
        for value in (0, 1, 2, 0x80000000, 0x122400, 0xffffffff):
            regs = [value] * len(REGS)
            if "(" in op:
                regs[0], regs[2], regs[5] = DATA, 1, DATA
                cpu.mem_write(STACK + 4084, value.to_bytes(4, "little"))
            for flags in (0, 0x8d5):
                compare(i, regs, flags, 0x40)
    first_mem = first_scan + len(scans) + len(swaps)
    for i in range(first_scan + len(scans), first_mem):
        for flags in (0, 0x8d5):
            compare(i, [0xab01fe23 + j for j in range(len(REGS))], flags)
    for i, op in enumerate(memory_bits, first_mem):
        # Clang folds stack spills into BT operands. Cover both outcomes
        # with the same memory word, including an ESP-relative source.
        for value in (0, 0xffffffff):
            cpu.mem_write(STACK + 4084, value.to_bytes(4, "little"))
            regs = [DATA, 1, 1, 2, 3, 4, STACK + 4108]
            for flags in (0, 1, 0x40, 0x41):
                compare(i, regs, flags, 0x41)
    for i, op in enumerate(doubles, len(ops) - len(doubles)):
        count = op.split()[1].rstrip(",")
        for n in ((0, 1, 2, 7, 31, 32, 33, 64, 255) if count == "%cl" else [int(count[1:])]):
            amount = n & 31
            # Zero preserves all flags. AF is undefined for nonzero shifts,
            # and OF is defined only when the effective count is one.
            mask = 0xffffffff if not amount else (0x8c5 if amount == 1 else 0xc5)
            for base in (0, 0xffffffff, 0x8b01fdea, 0x4027f456):
                regs = [base] * len(REGS)
                if base not in (0, 0xffffffff):
                    regs = [(base * (j + 1)) & 0xffffffff for j in range(len(REGS))]
                if count == "%cl":
                    regs[2] = (regs[2] & ~255) | n
                for flags in (0, 0x8d5):
                    compare(i, regs, flags, mask)
    print("XILIANOS CC LOWER PASS")


if __name__ == "__main__":
    main()
