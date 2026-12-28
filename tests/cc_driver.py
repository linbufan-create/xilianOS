# SPDX-License-Identifier: GPL-3.0-only
"""Exercise compiler diagnostics, header selection and output publication."""
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT / "build"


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
    print("XILIANOS CC DRIVER PASS")


if __name__ == "__main__":
    BUILD.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="obj_cc_test_", dir=BUILD) as tmp:
        test(Path(tmp))
