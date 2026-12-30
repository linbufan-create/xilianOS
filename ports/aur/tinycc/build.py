# SPDX-License-Identifier: GPL-3.0-only
"""Bootstrap TinyCC + a relocatable XilianOS runtime. Never run upstream scripts."""
from collections import Counter
from pathlib import Path
import argparse
import shutil
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
import xos_cc as cc
import compact

REV = "d348a9a51d32cece842b7885d27a411436d7887b"
URL = "https://github.com/TinyCC/tinycc.git"
CONFIG = """#define TCC_VERSION "0.9.27"
#define CONFIG_TCC_STATIC 1
#define TCC_MUSL 1
#define TCC_TARGET_I386 1
#define CONFIG_TCCDIR "/ram"
"""


def run(*cmd):
    subprocess.run(cmd, check=True)


def prepare(source, work):
    if not source.exists():
        run("git", "-c", "http.version=HTTP/1.1", "clone", "--branch", "release_0_9_27",
            "--single-branch", "--depth=1", URL, source)
    rev = subprocess.check_output(["git", "-C", source, "rev-parse", "HEAD"], text=True).strip()
    if rev != REV:
        raise ValueError("expected TinyCC revision " + REV)
    # Use only tracked C sources/headers at the pinned revision, never the worktree.
    listing = subprocess.check_output(["git", "-C", source, "ls-tree", "--name-only", REV], text=True)
    names = [name for name in listing.splitlines() if name.endswith((".h", ".c", ".def"))]
    names.extend(["include/stddef.h", "include/stdarg.h"])
    for name in names:
        path = work / name
        path.parent.mkdir(exist_ok=True)
        path.write_bytes(subprocess.check_output(["git", "-C", source, "show", REV + ":" + name]))
    (work / "config.h").write_text(CONFIG, encoding="ascii")
    lib = work / "libtcc.c"
    code = lib.read_text(encoding="utf-8")
    for call in ("free(ptr);", "malloc(size);", "realloc(ptr, size);"):
        if code.count(" " + call) != 1:
            raise ValueError("unexpected libtcc.c")
        code = code.replace(" " + call, " xt_" + call)
    lib.write_text(code, encoding="utf-8", newline="\n")
    # Upstream removes a pre-existing output and ignores short writes. RAMFS is tiny.
    path = work / "tccelf.c"
    text = path.read_text(encoding="utf-8")
    for old, new in [
        ("    read(fd, data, size);",
         '    if (read_section(fd, data, size)) tcc_error("short object read");'),
        ("    read(fd, ptr, size);",
         '    if (read_section(fd, ptr, size)) tcc_error("short section read");'),
        ('tcc_error_noabort("invalid section type");',
         'tcc_error_noabort("invalid section type: %s", sh_name);'),
        ("unlink(filename);\n    fd = open(filename, O_WRONLY | O_CREAT | O_TRUNC",
         "fd = open(filename, O_WRONLY | O_CREAT | O_EXCL"),
        ('f = fdopen(fd, "wb");', 'f = fdopen(fd, "wb");\n'
         '    if (!f) { close(fd); unlink(filename); return -1; }'),
        ("fclose(f);\n\n    return 0;", """if (fflush(f) || ferror(f)) {
        fclose(f);
        unlink(filename);
        return -1;
    }
    if (fclose(f)) { unlink(filename); return -1; }
    return 0;"""),
    ]:
        if text.count(old) != 1:
            raise ValueError("unexpected tccelf.c")
        text = text.replace(old, new)
    path.write_text(text, encoding="utf-8", newline="\n")
    compact.prepare(work)


def compiler(work, musl):
    sdk_headers(work)
    flags = ["zig", "cc", "-target", "x86-linux-musl", "-mcpu=i386",
             "-static", "-fno-pie", "-Oz", "-g0"]
    counts = Counter()
    objects = []
    libc = compact.sources(work, musl)
    for source in (HERE / "xtcc.c", HERE / "arena.c", HERE / "compact_rt.c", *libc):
        options = ["-std=gnu11", "-ffunction-sections", "-fdata-sections"]
        if source in libc:
            for include in ("src/internal", "arch/i386", "arch/generic", "src/include"):
                options.extend(["-I", musl / include])
            options += ["-D_GNU_SOURCE", "-Wno-parentheses"]
        else:
            options += ["-I", work, "-I", ROOT / "apps"]
        asm = work / (source.stem + ".s")
        run(*flags, *options, "-S", source, "-o", asm)
        asm.write_text(cc.lower(asm.read_text(encoding="utf-8"), counts),
                       encoding="utf-8", newline="\n")
        objects.append(asm)
    print("TinyCC i386 lowering", dict(counts), flush=True)
    run(*flags, "-no-pie", "-s", "-Wl,--image-base=0x100000",
        *objects, "-o", work / "xtcc.elf")
    compact.audit(work / "xtcc.elf")


def sdk_headers(work):
    from sdk import emit_headers
    emit_headers(work)


def runtime(work):
    # One object keeps the SDK within the 64 RAMFS node budget.
    objects = [work / "entry.o"]
    # TinyCC has no --wrap=main. Redirect startup only and leave the
    # application's main unresolved until the final link in the guest.
    run("clang", *cc.TARGET, "-x", "assembler-with-cpp", "-Dmain=__wrap_main",
        "-c", cc.PM / "entry.s", "-o", objects[0])
    profile = HERE.parent / "auto"
    counts = Counter()
    for i, source in enumerate([*cc.RUNTIME, profile / "libc.c", profile / "posix.c"]):
        obj = work / f"runtime{i}.o"
        options = ["-include", cc.PM / "include/config.h"] if i < len(cc.RUNTIME) else [
            "-I", profile / "include", "-D__real_main=main"]
        asm = obj.with_suffix(".s")
        run("clang", *cc.TARGET, *options, *cc.FLAGS, "-ffreestanding", "-fno-addrsig",
            "-fno-function-sections", "-fno-data-sections", "-Werror", "-S", source, "-o", asm)
        asm.write_text(cc.lower(asm.read_text(encoding="utf-8"), counts),
                       encoding="utf-8", newline="\n")
        run("clang", *cc.TARGET, "-c", asm, "-o", obj)
        objects.append(obj)
    run(*cc.linker(), "-m", "elf_i386", "-r", "-o", work / "xlib.o", *objects)
    symbols = subprocess.check_output(["objdump", "-t", work / "xlib.o"], text=True)
    undefined = [line.split()[-1] for line in symbols.splitlines() if "*UND*" in line]
    if undefined != ["main"]:
        raise ValueError(f"expected only guest main to remain unresolved, got {undefined}")
    print("SDK i386 lowering", dict(counts), flush=True)


def stage(work):
    files = {"/ram/xtcc": work / "xtcc.elf", "/ram/xlib.o": work / "xlib.o"}
    with (work / "sdk.h").open("x", encoding="ascii") as out:
        for i, path in enumerate(files.values()):
            data = path.read_bytes()
            out.write(f"static const unsigned char data{i}[] = {{\n")
            for start in range(0, len(data), 32):
                out.write(",".join(map(str, data[start:start+32])) + ",\n")
            out.write("};\n")
        out.write("static const struct item sdk[] = {\n")
        for i, name in enumerate(files):
            out.write(f'  {{"{name}", data{i}, sizeof data{i}}},\n')
        out.write("};\n")
    run(sys.executable, "-B", ROOT / "scripts/xos_cc.py", "-Werror", "-I", work,
        "-o", work / "stage.elf", HERE / "stage.c")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=cc.BUILD / "tinycc-src")
    parser.add_argument("--musl", type=Path, help="Zig bundled lib/libc/musl source tree")
    args = parser.parse_args()
    zig = shutil.which("zig")
    if not zig:
        parser.error("zig cc is required")
    musl = args.musl or Path(zig).resolve().parent / "lib/libc/musl"
    if not (musl / "src/stdio/vfprintf.c").is_file():
        parser.error("specify the matching Zig musl source tree with --musl")
    out = cc.BUILD / "tinycc"
    out.mkdir(exist_ok=True, parents=True)
    with tempfile.TemporaryDirectory(dir=cc.BUILD, prefix="obj_xtcc_") as tmp:
        work = Path(tmp)
        prepare(args.source, work)
        compiler(work, musl)
        runtime(work)
        stage(work)
        for name, sources in [
            ("rtc", [ROOT / "tests/pc_realtime.c"]),
            ("xmakepkg", [HERE.parent / "guest/xmakepkg.c", ROOT / "kernel/elf32.c"]),
        ]:
            run(sys.executable, "-B", ROOT / "scripts/xos_cc.py", "-Werror",
                "-o", work / (name + ".elf"), *sources)
        for name in ["stage.elf", "xtcc.elf", "xlib.o", "xmakepkg.elf", "rtc.elf"]:
            shutil.copyfile(work / name, out / name)
            print(name, (out / name).stat().st_size)


if __name__ == "__main__":
    main()
