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
BIT = re.compile(rf"btl\s+({REG}|\$[0-9]+),\s*({REG})")
COPY = re.compile(r"rep\s*[; ]\s*movs([bwl])\s+\(%esi\),\s*%es:\(%edi\)")
FILL = re.compile(r"rep\s*[; ]\s*stos([bwl])\s+(%al|%ax|%eax),\s*%es:\(%edi\)")
# This is a guard for known code generation gaps, not an ISA proof.
UNSUPPORTED = re.compile(
    r"^(?:rep\w*|bt[csr]?|bs[fr]|bswap|cld|std|cmov\w*|xadd|cmpxchg\w*|lock|"
    r"sh[lr]d|movs[bwd]|stos[bwd]|lods[bwd]|scas[bwd]|cmps[bwd]|f\w+)\b")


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
        if in_asm or not (bit or copy or fill or scan):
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
        elif bit:
            # Push the base before changing ECX, including for BT ECX,ECX.
            # The index is modulo 32. BT changes CF and preserves ZF.
            index, base = bit.groups()
            counts["bt"] += 1
            ops = ["pushl %eax", "pushl %ecx", f"pushl {base}", f"movl {index}, %ecx",
                   "popl %eax", "setz %ch", "shrl %cl, %eax", "testb $1, %al",
                   f"jz {label}_zero", "cmpb $1, %ch", "stc", f"jmp {label}_out",
                   f"{label}_zero:", "cmpb $1, %ch", "clc", f"{label}_out:",
                   "popl %ecx", "popl %eax"]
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


def build(args, work, *, profile=None):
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
