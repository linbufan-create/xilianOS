# SPDX-License-Identifier: GPL-3.0-only
"""Check ELF files offline with the XilianOS UART layout and kernel loader."""

import argparse
import os
from pathlib import Path
import stat
import subprocess
import sys
from tempfile import TemporaryDirectory


ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT / "build"


def build_checker(directory, self_reloc=False):
    helper = directory / "check_elf.exe"
    env = dict(os.environ, TMP=str(directory), TEMP=str(directory), TMPDIR=str(directory))
    sources = [ROOT / "scripts/check_elf.c", ROOT / "kernel/elf32.c", ROOT / "kernel/linux_stack.c"]
    subprocess.run(["gcc", "-std=c11", "-O2", "-Wall", "-Wextra", "-Werror",
                    *([] if self_reloc else ["-DXOS_NO_PIE_REL"]), *sources, "-o", helper], cwd=directory, env=env,
                   stdin=subprocess.DEVNULL, check=True, timeout=60)
    return helper


def check_file(helper, name, gs_tls=False):
    path = Path(name)
    # Refuse Windows device names before even attempting to stat a COM port.
    if os.name == "nt":
        reserved = os.path.isreserved(name) if hasattr(os.path, "isreserved") else path.is_reserved()
        if reserved or name.replace("/", "\\").startswith(("\\\\.\\", "\\\\?\\")):
            return False, "Expected a regular file, not a device path"
    if not stat.S_ISREG(path.stat().st_mode):
        return False, "Expected a regular file"
    with path.open("rb") as source:
        if not stat.S_ISREG(os.fstat(source.fileno()).st_mode):
            return False, "Expected a regular file"
        result = subprocess.run([helper] + (["--gs-tls"] if gs_tls else []), cwd=helper.parent, stdin=source,
                                stdout=subprocess.PIPE, text=True, timeout=10)
    if result.returncode not in (0, 1) or not result.stdout.strip():
        return False, f"Checker failed with status {result.returncode}"
    return result.returncode == 0, result.stdout.strip()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("files", metavar="FILE", nargs="+")
    parser.add_argument("--gs-tls", action="store_true", help="allow validated static TLS on GS_TLS hardware")
    parser.add_argument("--self-reloc", action="store_true", help="accept guest-managed i386 relative fixups")
    args = parser.parse_args()
    print("Layout only. No guest execution or serial I/O. No instruction or syscall compatibility guarantee.")
    rejected = False
    try:
        BUILD.mkdir(exist_ok=True)
        with TemporaryDirectory(dir=BUILD, prefix="check_elf_") as directory:
            helper = build_checker(Path(directory), args.self_reloc)
            for name in args.files:
                try:
                    ok, detail = check_file(helper, name, args.gs_tls)
                except (OSError, subprocess.SubprocessError) as exc:
                    ok, detail = False, str(exc)
                print("OK" if ok else "REJECT", ascii(name), detail)
                rejected |= not ok
    except (OSError, subprocess.SubprocessError) as exc:
        print(f"ELF preflight setup failed: {exc}", file=sys.stderr)
        return 2
    return int(rejected)


if __name__ == "__main__":
    sys.exit(main())
