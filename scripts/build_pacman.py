# SPDX-License-Identifier: GPL-3.0-only
"""Build a static, local-only pacman for the XilianOS Linux i386 ABI."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

from prepare_pacman import BUILD, prepare
import prepare_tinf

ROOT = BUILD.parent
PORT = ROOT / "ports/pacman"
sys.path.insert(0, str(PORT))
import alpm_port
import frontend_port


def link_command():
    ld = shutil.which("ld.lld")
    if ld:
        return [ld]
    rust = subprocess.check_output(["rustc", "--print", "sysroot"], text=True).strip()
    return [Path(rust) / "lib/rustlib/x86_64-pc-windows-msvc/bin/rust-lld.exe",
            "-flavor", "gnu"]


def archive_units():
    source = prepare_tinf.prepare()
    return [(PORT / "archive_port.c", [source])] + [
        (source / filename, []) for filename in ("crc32.c", "tinfgzip.c", "tinflate.c")
    ]


def build(archive=None):
    src = prepare(archive)
    objects = Path(tempfile.mkdtemp(prefix="obj_pacman_", dir=BUILD))
    print("Build directory:", objects, flush=True)
    backend = objects / "libalpm"
    frontend = objects / "pacman"
    backend.mkdir()
    frontend.mkdir()
    # Each upstream tree has headers named util.h and package.h.
    alpm, cli = src / "lib/libalpm", src / "src/pacman"
    units = [(p, [alpm]) for p in alpm_port.prepare(src, backend)]
    units += [(p, [cli, alpm]) for p in frontend_port.prepare(src, frontend)]
    units += [(PORT / name, []) for name in ("entry.s", "getopt.c", "strings.c", "posix.c")]
    units += archive_units()
    units += [(PORT / name, [alpm]) for name in ("transaction.c", "repository.c", "local_query.c")]
    units += [(ROOT / "libc" / (name + ".c"), []) for name in
              ("start", "string", "heap", "files", "stdio", "format")]
    image = compile_guest(objects, units)
    output = BUILD / "pacman.elf"
    shutil.copyfile(image, output)
    print(output, output.stat().st_size, "bytes")


def compile_guest(objects, units):
    """Compile an isolated i386 Linux guest and check the compact ISA subset."""
    target = ["--target=i386-linux-gnu", "-march=i386"]
    flags = ["-std=c11", "-Oz", "-ffreestanding", "-nostdlibinc", "-msoft-float",
             "-mno-sse", "-mno-mmx", "-fno-pic", "-fno-pie", "-fno-stack-protector",
             "-fno-unwind-tables", "-fno-asynchronous-unwind-tables",
             "-ffunction-sections", "-fdata-sections", "-Wall", "-Wextra", "-Werror",
             "-DXOS_PACMAN=1", "-DXLC_LINUX_FS=1", "-DXOS_INT80=1",
             "-include", PORT / "include/config.h", "-I", PORT / "include", "-I", PORT,
             "-I", ROOT / "libc/include", "-I", ROOT / "apps"]

    def compile_one(job):
        i, (source, includes) = job
        obj = objects / f"{i}_{source.stem}.o"
        args = [] if source.suffix == ".s" else flags + ["-I" + str(p) for p in includes]
        if includes:
            # Upstream treats each successful fgets as a complete config or
            # metadata record. Reject a truncated line before interpreting it.
            args.append("-Dfgets=pm_readline")
        # Clang folds whitespace tests, switches and transaction flag checks into BT/BSF at -Oz.
        # Keep the upstream logic intact on the compact instruction set.
        if source.name in ("cli_util.c", "cli_pacman.c", "cli_database.c",
                           "alpm_util.c", "alpm_trans.c", "alpm_add.c"):
            args.append("-O0")
        subprocess.run(["clang", *target, *args, "-c", source, "-o", obj], check=True)
        return obj

    with ThreadPoolExecutor(max_workers=4) as pool:
        compiled = list(pool.map(compile_one, enumerate(units)))
    image = objects / "pacman.elf"
    subprocess.run([*link_command(), "-m", "elf_i386", "-static", "--gc-sections",
                    "--fatal-warnings", "--image-base=0x100000", "-e", "_start",
                    "-o", image, *compiled], check=True)
    listing = subprocess.check_output(["objdump", "-d", "-Mintel", image], text=True)
    (objects / "pacman.lst").write_text(listing, encoding="utf-8")
    bad = re.search(r"^.*\s(?:rep(?:n?z)?|bt|bsf|bsr)\s.*$", listing, re.M)
    if bad:
        raise ValueError(f"unsupported compact instruction: {bad[0]}")
    if image.stat().st_size > 3145728:
        raise ValueError("pacman exceeds the 3 MiB staging limit")
    return image


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, help="use a local pacman tarball offline")
    try:
        build(parser.parse_args().archive)
    except (OSError, subprocess.CalledProcessError, ValueError) as exc:
        parser.exit(1, f"pacman build failed: {exc}\n")
