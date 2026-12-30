# SPDX-License-Identifier: GPL-3.0-only
"""Cross-compile trusted C sources for the baseline XilianOS Linux i386 ABI."""
import argparse
from collections import Counter
from pathlib import Path
import re
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT / "build"
PM = ROOT / "ports/pacman"
TARGET = ["--target=i386-linux-gnu", "-march=i386"]
FLAGS = [
    "-std=c11", "-Oz", "-fno-ident", "-nostdlibinc", "-msoft-float", "-mno-sse",
    "-mno-mmx", "-fno-pic", "-fno-pie", "-fno-stack-protector", "-fno-unwind-tables",
    "-fno-asynchronous-unwind-tables", "-ffunction-sections", "-fdata-sections",
    "-Wall", "-Wextra", "-DXOS_INT80=1", "-DXOS_PACMAN=1", "-DXLC_LINUX_FS=1",
    "-I", PM / "include", "-I", ROOT / "libc/include",
    "-I", ROOT / "apps", "-I", ROOT / "libc",
]
RUNTIME = [PM / f"{name}.c" for name in ("getopt", "strings", "posix")] + [
    ROOT / f"libc/{name}.c" for name in ("start", "string", "heap", "files", "stdio", "format")]
REG = r"%e(?:[abcd]x|[sd]i|bp)"
MEM = rf"(?:-?\d+)?\((?:{REG}|%esp)(?:,{REG},[1248])?\)"
SCAN = re.compile(rf"(bs[fr])l\s+({REG}|{MEM}),\s*({REG})")
BIT = re.compile(rf"(bt[csr]?)l\s+({REG}|\$[0-9]+),\s*({REG})")
BIT_MEMORY = re.compile(rf"btl\s+\$(\d+),\s*({MEM})")
SWAP = re.compile(rf"bswapl\s+({REG})")
DOUBLE = re.compile(rf"(sh[lr]d)l\s+(%cl|\$[0-9]+),\s*({REG}),\s*({REG})")
COPY = re.compile(r"rep\s*[; ]\s*movs([bwl])\s+\(%esi\),\s*%es:\(%edi\)")
FILL = re.compile(r"rep\s*[; ]\s*stos([bwl])\s+(%al|%ax|%eax),\s*%es:\(%edi\)")
# This is a guard for known code generation gaps, not an ISA proof.
UNSUPPORTED = re.compile(
    r"^(?:rep\w*|bt[csr]?|bs[fr]|bswap|cld|std|cmov\w*|xadd|cmpxchg\w*|lock|"
    r"sh[lr]d|movs[bwd]|stos[bwd]|lods[bwd]|scas[bwd]|cmps[bwd]|f\w+)\b")


def double_shift(match, label):
    # Save the original operands before borrowing EAX and ECX, even for
    # SHRD %cl,%ecx,%ecx. Only write the result after restoring scratch regs.
    op, count, source, dst = match.groups()
    ops = [f"pushl {dst}", "pushl %ecx", "pushl %eax", f"movl {source}, %eax"]
    if count == "%cl":
        # Scale the low five bits into bits 7:3 without changing flags.
        # A masked count of zero must leave *all* status flags unchanged.
        ops += ["leal (,%ecx,8), %ecx", "movzbl %cl, %ecx", f"jecxz {label}_done",
                "shrl $3, %ecx"]
    else:
        amount = int(count[1:]) & 31
        if not amount:
            return []
        ops.append(f"movl ${amount}, %ecx")
    # One-bit shifts propagate the source bit through CF and set the
    # destination's carry and single-count overflow. LOOP preserves both.
    shift, rotate = ("shll", "rcll") if op == "shld" else ("shrl", "rcrl")
    ops += [f"{label}_loop:", f"{shift} $1, %eax", f"{rotate} $1, 8(%esp)",
            f"loop {label}_loop"]
    # TEST supplies SF/ZF/PF. ROR then restores CF and OF without touching
    # those flags: AL[0] becomes CF and AL[7] xor AL[0] becomes OF.
    ops += ["setc %al", "seto %ah", "xorb %al, %ah", "rorb $1, %ah", "orb %ah, %al",
            "testl $-1, 8(%esp)", "rorb $1, %al", f"{label}_done:",
            "popl %eax", "popl %ecx", f"popl {dst}"]
    return ops


def lower(assembly, counts):
    """Replace only the canonical AT&T instructions emitted by Clang."""
    result = []
    in_asm = False
    for line in assembly.splitlines():
        text = line.strip()
        if text in ("#APP", "#NO_APP"):
            in_asm = text == "#APP"
        ins = text.partition("#")[0].rstrip()
        bit, copy, fill = BIT.fullmatch(ins), COPY.fullmatch(ins), FILL.fullmatch(ins)
        scan = SCAN.fullmatch(ins)
        read_bit = BIT_MEMORY.fullmatch(ins)
        swap, double = SWAP.fullmatch(ins), DOUBLE.fullmatch(ins)
        if in_asm or not (bit or read_bit or copy or fill or scan or swap or double):
            result.append(line)
            continue
        label = f".Lxos_cc_{len(result)}"
        if scan:
            # Snapshot before changing any register (including an address base).
            # Only ZF is defined. Keep dst intact on zero, and restore ESP via LEA.
            op, source, dst = scan.groups()
            counts[op] += 1
            tmp = "%ecx" if dst == "%eax" else "%eax"
            start, step, shift = (-1, "incl", "shrl") if op == "bsf" else (32, "decl", "shll")
            ops = [f"pushl {source}", f"pushl {tmp}", f"movl 4(%esp), {tmp}",
                   f"testl {tmp}, {tmp}", f"jz {label}_done", f"movl ${start}, {dst}",
                   f"{label}_loop:", f"{step} {dst}", f"{shift} $1, {tmp}", f"jnc {label}_loop",
                   f"orl $1, {tmp}", f"{label}_done:", f"popl {tmp}", "leal 4(%esp), %esp"]
        elif read_bit:
            # Only immediate BT, never a modifying bit op. PUSH evaluates the
            # source with the original ESP. Do not write back to a read-only
            # memory operand. ROR sets CF without changing the restored ZF.
            index, source = read_bit.groups()
            counts["bt-mem"] += 1
            mask = 1 << (int(index) & 31)
            ops = [f"pushl {source}", "pushl %eax", "setz %ah", f"testl ${mask}, 4(%esp)",
                   "setnz %al", "cmpb $1, %ah", "rorb $1, %al", "popl %eax", "leal 4(%esp), %esp"]
        elif bit:
            # Use a separate destination slot so index and base can alias
            # each other or either scratch register. SHL masks the index.
            op, index, base = bit.groups()
            counts[op] += 1
            ops = [f"pushl {base}", "pushl %eax", "pushl %ecx", f"movl {index}, %ecx",
                   "setz %ch", "movl $1, %eax", "shll %cl, %eax",
                   "testl %eax, 8(%esp)", "setnz %cl"]
            if op == "bts":
                ops.append("orl %eax, 8(%esp)")
            elif op == "btr":
                ops += ["notl %eax", "andl %eax, 8(%esp)"]
            elif op == "btc":
                ops.append("xorl %eax, 8(%esp)")
            # Restore ZF, then rotate the old bit into CF without changing ZF.
            ops += ["cmpb $1, %ch", "rorb $1, %cl", "popl %ecx", "popl %eax", f"popl {base}"]
        elif swap:
            # MOVs preserve every flag, including when dst is EAX.
            counts["bswap"] += 1
            ops = [f"pushl {swap[1]}", "pushl %eax"]
            for lo, hi in ((4, 7), (5, 6)):
                ops += [f"movb {lo}(%esp), %al", f"movb {hi}(%esp), %ah",
                        f"movb %ah, {lo}(%esp)", f"movb %al, {hi}(%esp)"]
            ops += ["popl %eax", f"popl {swap[1]}"]
        elif double:
            counts[double[1]] += 1
            ops = double_shift(double, label)
        else:
            # The C ABI requires DF clear. LEA, JECXZ and LOOP preserve flags.
            suffix = (copy or fill)[1]
            width, acc = {"b": (1, "%al"), "w": (2, "%ax"), "l": (4, "%eax")}[suffix]
            if fill and fill[2] != acc:
                raise ValueError("invalid STOS operand")
            counts["rep-movs" if copy else "rep-stos"] += 1
            ops = [f"jecxz {label}_done"]
            if copy:
                ops.append("pushl %eax")
            ops.append(f"{label}_loop:")
            if copy:
                ops += [f"mov{suffix} (%esi), {acc}", f"leal {width}(%esi), %esi"]
            ops += [f"mov{suffix} {acc}, (%edi)", f"leal {width}(%edi), %edi", f"loop {label}_loop"]
            if copy:
                ops.append("popl %eax")
            ops.append(f"{label}_done:")
        result.extend("\t" + op for op in ops)
    return "\n".join(result) + "\n"


def linker():
    ld = shutil.which("ld.lld")
    if ld:
        return [ld]
    rust = Path(subprocess.check_output(["rustc", "--print", "sysroot"], text=True).strip())
    return [rust / "lib/rustlib/x86_64-pc-windows-msvc/bin/rust-lld.exe", "-flavor", "gnu"]


def audit(image):
    lines = subprocess.check_output(["objdump", "-d", "-Mintel", "--no-show-raw-insn", image],
                                    text=True).splitlines()
    code = [m[1] for line in lines if (m := re.match(r"^\s*[0-9a-f]+:\s+(.+)", line))]
    if not code:
        raise ValueError("empty disassembly")
    for ins in code:
        if UNSUPPORTED.match(ins) or "(bad)" in ins:
            raise ValueError("unsupported compact instruction: " + ins)
    subprocess.run([sys.executable, "-I", "-B", ROOT / "scripts/check_elf.py", image], check=True)


def build(args, work, *, profile=None, unit_flags=None, wrap_main=False):
    counts = Counter()
    objs = [work / "entry.o"]
    subprocess.run(["clang", *TARGET, "-c", PM / "entry.s", "-o", objs[0]], check=True)
    user = [path.resolve(strict=True) for path in args.sources]
    if any(path.suffix != ".c" or not path.is_file() for path in user):
        raise ValueError("expected local C source files")
    if (args.output.resolve() in user + RUNTIME or args.output.is_symlink() or
            (args.output.exists() and any(args.output.samefile(src) for src in user + RUNTIME))):
        raise ValueError("refusing to overwrite input or symlink")
    for i, source in enumerate(user + RUNTIME):
        obj = work / f"unit{i}.o"
        cmd = ["clang", *TARGET]
        if profile and i < len(user):
            cmd += ["-I", profile]
        cmd += FLAGS
        # Keep pacman version and installation macros out of ordinary programs.
        if i >= len(user) or args.freestanding:
            cmd += ["-include", PM / "include/config.h"]
        if i < len(user):
            # User include paths and macros must never alter the runtime.
            cmd += ["-ffreestanding"] if args.freestanding else ["-fno-builtin"]
            if args.Werror:
                cmd.append("-Werror")
            cmd += ["-I" + str(p.resolve(strict=True)) for p in args.I] + ["-D" + d for d in args.D]
            if unit_flags:
                for flag in unit_flags.get(source, ()):
                    if not flag.startswith(("-D", "-I")) or len(flag) == 2:
                        raise ValueError("expected joined -D or -I per-unit flags")
                    cmd.append(flag)
            asm = work / f"unit{i}.s"
            subprocess.run([*cmd, "-S", source, "-o", asm], check=True)
            code = lower(asm.read_text(encoding="utf-8"), counts)
            asm.write_text(code, encoding="utf-8", newline="\n")
            cmd = ["clang", *TARGET]
            source = asm
        else:
            cmd += ["-ffreestanding", "-Werror"]
        subprocess.run([*cmd, "-c", source, "-o", obj], check=True)
        objs.append(obj)
    image = work / "program.elf"
    subprocess.run([*linker(), "-m", "elf_i386", "-static", "--gc-sections", "--strip-all",
                    *(["--wrap=main"] if wrap_main else []),
                    *("--undefined=" + name for name in args.retain), "--fatal-warnings",
                    "--image-base=0x100000", "-e", "_start", "-o", image, *objs], check=True)
    audit(image)
    print("xos-cc: compact i386, lowered", dict(counts), flush=True)
    # Publish only after the linker, disassembler and kernel layout check agree.
    shutil.copyfile(image, args.output)
    print(args.output.resolve())
    return dict(counts)


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("-o", dest="output", required=True, type=Path)
    parser.add_argument("-I", action="append", type=Path, default=[])
    parser.add_argument("-D", action="append", default=[])
    parser.add_argument("-Werror", action="store_true")
    parser.add_argument("--freestanding", action="store_true", help="compile a port with its own C environment")
    parser.add_argument("--retain", action="append", default=[], help="keep an otherwise unused symbol")
    parser.add_argument("sources", nargs="+", type=Path)
    args = parser.parse_args()
    try:
        BUILD.mkdir(exist_ok=True)
        with TemporaryDirectory(dir=BUILD, prefix="obj_cc_") as directory:
            build(args, Path(directory))
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        print(f"xos-cc: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
