# SPDX-License-Identifier: GPL-3.0-only
"""Adapt the pinned TinyCC and Zig's musl for a single-threaded integer target."""
import re
import subprocess
import sys
from pathlib import Path

ERROR = 'tcc_error("floating point is unsupported on compact i386");'

# Intentionally narrower than all opcodes recognised by the RTL. Review a
# new compiler's output before extending this list. The scan covers static
# disassembly, not correctness of arbitrary control flow or guest outputs.
INTEGER = set("""
adc add and call cbw cdq cmp cwd cwde dec div hlt idiv imul inc int int3
jecxz jmp lea leave loop mov movsx movzx mul neg nop not or pop push
rcl rcr ret rol ror sar sbb shl shr sub test xchg xor
""".split())
INTEGER.update(prefix + cond for prefix in ("j", "set")
               for cond in "a ae b be e g ge l le ne no np ns o p s".split())
REG = r"e(?:[abcd]x|[sd]i|bp|sp)"
SPECIAL = re.compile(r"\b(?:cs|es|fs|ss|[cd]r[0-9]+|[xyz]?mm[0-9]+)\b|(?:QWORD|TBYTE) PTR")


def supported(ins):
    words = ins.split(None, 1)
    if not words or words[0] not in INTEGER or SPECIAL.search(ins):
        return False
    args = words[1] if len(words) == 2 else ""
    if words[0] == "xchg":
        return bool(re.fullmatch(REG + "," + REG, args))
    if words[0] == "int":
        return args == "0x80"
    if re.search(r"\b(?:ds|gs)\b(?!:)", args):
        return words[0] == "mov" and bool(re.fullmatch("gs," + REG, args))
    return True


def audit(path):
    dis = subprocess.check_output(["objdump", "-d", "-z", "-Mintel", "--no-show-raw-insn", path],
                                  text=True)
    seen = 0
    for line in dis.splitlines():
        match = re.match(r"^\s*[0-9a-f]+:\s+(.+)", line)
        if not match:
            continue
        if not supported(match[1]):
            raise ValueError("unsupported instruction in xtcc: " + line.strip())
        seen += 1
    if not seen:
        raise ValueError("empty xtcc disassembly")
    check = Path(__file__).resolve().parents[3] / "scripts/check_elf.py"
    subprocess.run([sys.executable, "-I", "-B", check, "--gs-tls", path], check=True)
    print("TinyCC compact instruction audit:", seen, flush=True)


def replace(text, before, after):
    if text.count(before) != 1:
        raise ValueError("unexpected upstream code near " + repr(before[:60]))
    return text.replace(before, after)


def section(text, first, end, replacement):
    if text.count(first) != 1:
        raise ValueError("unexpected upstream code near " + repr(first[:60]))
    start = text.index(first)
    return text[:start] + replacement + text[text.index(end, start + len(first)):]


def save(path, text):
    path.write_text(text, encoding="utf-8", newline="\n")


def prepare(work):
    # Leave real files to TinyCC. A virtual header uses the same buffer
    # ownership and EOF handling as an in-memory macro definition.
    lib = work / "libtcc.c"
    code = replace(lib.read_text(encoding="utf-8"),
                   '    int fd;\n    if (strcmp(filename, "-") == 0)',
                   '    int fd;\n    if (open_sdk(s1, filename)) return 0;\n'
                   '    if (strcmp(filename, "-") == 0)')
    # TCC_VERSION is pinned by build.py. Avoid linking all of scanf to
    # parse a compile-time constant.
    code = section(code, "        char buffer[32]; int a,b,c;", "\n    }",
                   '        tcc_define_symbol(s, "__TINYC__", "927");')
    save(lib, code)

    # Refuse floats where tokens and types are parsed, before any folding
    # or target code emission. Keep integer literal and integer cast rules.
    pp = work / "tccpp.c"
    code = replace(pp.read_text(encoding="utf-8"), "goto float_frac_parse;", ERROR)
    code = section(code, "        if (b != 10) {\n            /* NOTE: strtox should support",
                   "\n    } else {\n        unsigned long long n,", "        " + ERROR)
    # XilianOS has no local timezone database. Expand __DATE__ and
    # __TIME__ against the UTC clock without a filesystem timezone lookup.
    code = replace(code, "        time(&ti);\n        tm = localtime(&ti);",
                   "        struct timespec ts;\n"
                   "        if (clock_gettime(CLOCK_REALTIME, &ts) || !(tm = gmtime(&ts.tv_sec)))\n"
                   '            tcc_error("UTC clock unavailable for date/time macro");')
    code = replace(code, "        time_t ti;\n", "")
    save(pp, code)

    gen = work / "tccgen.c"
    code = gen.read_text(encoding="utf-8")
    code = section(code, "        case TOK_FLOAT:", "        case TOK_ENUM:",
                   "        case TOK_FLOAT: case TOK_DOUBLE:\n            " + ERROR + "\n")
    code = section(code, "    case TOK___NAN__:", "\n    default:",
                   "    case TOK___NAN__: case TOK___SNAN__: case TOK___INF__:\n        " + ERROR + "\n")
    code = replace(code, "return bt == VT_LDOUBLE || bt == VT_DOUBLE || bt == VT_FLOAT || bt == VT_QFLOAT;",
                   "if (bt == VT_LDOUBLE || bt == VT_DOUBLE || bt == VT_FLOAT || bt == VT_QFLOAT)\n"
                   "        " + ERROR + "\n    return 0;")
    code = section(code, "            if (sbt == VT_FLOAT)\n                vtop->c.ld",
                   "                else if (sbt == (VT_LLONG|VT_UNSIGNED))",
                   "            {\n                if (sf || df) " + ERROR + "\n")
    code = section(code, "case VT_FLOAT:\n\t\t*(float*)ptr", "#if PTR_SIZE != 8",
                   "case VT_FLOAT: case VT_DOUBLE: case VT_LDOUBLE:\n                " + ERROR + "\n")
    save(gen, code)


def sources(work, musl):
    # Musl still owns integer formatting and stream buffering. Return
    # EINVAL for a floating format even on the argument pre-scan.
    root = musl / "src"
    fmt = (root / "stdio/vfprintf.c").read_text(encoding="utf-8")
    fmt = replace(fmt, "if (!st) goto inval;", "if (!st || st == DBL || st == LDBL) goto inval;")
    fmt = section(fmt, "break; case DBL:", "\n\t}\n}", "break;")
    fmt = replace(fmt, "l = fmt_fp(f, arg.f, w, p, fl, t);", "goto inval;")
    save(work / "vfprintf.c", fmt)
    # The XilianOS PC target supplies the clock syscall. No vDSO.
    clock = (root / "time/clock_gettime.c").read_text(encoding="utf-8")
    save(work / "clock_gettime.c", replace(clock, '#include "atomic.h"',
                                            '#include "atomic.h"\n#undef VDSO_CGT_SYM'))
    return [work / "vfprintf.c", work / "clock_gettime.c",
            *(root / path for path in ("env/__libc_start_main.c", "fcntl/open.c", "stdio/fopen.c",
                                      "stdio/__fdopen.c", "internal/intscan.c", "mman/mmap.c"))]
