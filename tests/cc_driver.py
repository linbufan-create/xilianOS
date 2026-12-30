# SPDX-License-Identifier: GPL-3.0-only
"""Exercise compiler diagnostics, header selection and output publication."""
import argparse
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT / "build"
sys.path.insert(0, str(ROOT / "scripts"))
import xos_cc


def build_sample(directory):
    # Exercise real Clang output and check that unit options stay local.
    source, wrapper = directory / "user.c", directory / "wrapper.c"
    (directory / "parameter.h").write_text("#define SHIFT 8\n", encoding="ascii")
    source.write_text("""
#include <parameter.h>
unsigned setbit(unsigned x, unsigned n) { return x | (1u << n); }
unsigned clearbit(unsigned x, unsigned n) { return x & ~(1u << n); }
unsigned togglebit(unsigned x, unsigned n) { return x ^ (1u << n); }
unsigned swap(unsigned x) { return __builtin_bswap32(x); }
unsigned left(unsigned x, unsigned y, unsigned n) { return (x << n) | (y >> (32 - n)); }
unsigned right(unsigned x, unsigned y, unsigned n) { return (x >> n) | (y << (32 - n)); }
int main(void) { return SHIFT + EXTRA; }
""", encoding="ascii")
    wrapper.write_text("""
#ifdef EXTRA
#error per-unit option leaked
#endif
unsigned setbit(unsigned, unsigned);
unsigned clearbit(unsigned, unsigned);
unsigned togglebit(unsigned, unsigned);
unsigned swap(unsigned);
unsigned left(unsigned, unsigned, unsigned);
unsigned right(unsigned, unsigned, unsigned);
int __real_main(void);
int __wrap_main(void) {
    if (__real_main() != 11) return 1;
    if (setbit(1, 31) != 0x80000001 || clearbit(15, 2) != 11 || togglebit(7, 0) != 6) return 2;
    if (swap(0x01234567) != 0x67452301) return 3;
    if (left(0x01234567, 0x89abcdef, 8) != 0x23456789) return 4;
    if (right(0x01234567, 0x89abcdef, 8) != 0xef012345) return 5;
    return 0;
}
""", encoding="ascii")
    args = argparse.Namespace(sources=[source, wrapper], I=[], D=[], retain=[],
                              output=directory / "sample.elf", Werror=True, freestanding=False)
    options = {source.resolve(): ["-I" + str(directory), "-DEXTRA=3"]}
    lowered = xos_cc.build(args, directory, unit_flags=options, wrap_main=True)
    if not {"bts", "btr", "btc", "bswap", "shld", "shrd"} <= set(lowered):
        raise AssertionError(lowered)
    return args.output.read_bytes()



def test(directory):
    source = directory / "test.c"
    output = directory / "previous.elf"
    keep = b"previous build"
    output.write_bytes(keep)

    def compile_unit(text, reason=None, *options):
        source.write_text(text, encoding="ascii")
        result = subprocess.run([sys.executable, "-B", ROOT / "scripts/xos_cc.py",
                                 "-o", output, *options, source], capture_output=True, text=True)
        if reason:
            if not result.returncode or reason not in result.stderr or output.read_bytes() != keep:
                raise AssertionError(result)
            print("rejected", reason)
        elif result.returncode or not output.read_bytes().startswith(b"\x7fELF\x01\x01"):
            raise AssertionError(result)

    compile_unit("#include <missing_xos_header.h>\n", "missing_xos_header.h")
    compile_unit("extern int unavailable(void); int main(void){return unavailable();}",
                 "undefined symbol: unavailable")
    compile_unit('int main(void){__asm__ volatile("cld");return 0;}', "unsupported compact instruction: cld")
    (directory / "value.h").write_text("#define VALUE 10\n", encoding="ascii")
    compile_unit("#include <value.h>\n#ifdef PACKAGE_VERSION\n#error leaked configuration\n#endif\n"
                 "int main(void){return VALUE + EXTRA;}", None, "-I", directory, "-DEXTRA=3", "-Werror")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--guest", action="store_true", help="run the compiler sample in XilianOS")
    args = parser.parse_args()
    BUILD.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="obj_cc_test_", dir=BUILD) as tmp:
        test(Path(tmp))
        sample = build_sample(Path(tmp))
        if args.guest:
            from boot_i386 import IMAGE, boot
            from uart_elf import cases, packets, transfer
            transfer(sample, "ELF OK\r\nExit 0")
            boot(IMAGE.read_bytes(), tuple(cases), packets)
    print("XILIANOS CC DRIVER PASS")
