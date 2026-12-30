# SPDX-License-Identifier: GPL-3.0-only
"""Build an i386 header set from TinyCC, libc and the automatic AUR profile."""
from pathlib import Path
import re

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
LIBC = ROOT / "libc/include"
PM = ROOT / "ports/pacman/include"
AUTO = HERE.parent / "auto/include"


def header_files(work):
    # TinyCC's own stddef.h also supplies all eight exact-width integer types.
    headers = {name: (work / "include" / name).read_text(encoding="ascii")
               for name in ("stdarg.h", "stddef.h")}
    headers["stdbool.h"] = """#define bool _Bool
#define false 0
#define true 1
#define __bool_true_false_are_defined 1
"""
    headers["stdint.h"] = """#include <stddef.h>
typedef int64_t intmax_t;
typedef uint64_t uintmax_t;
#define INT8_MAX 127
#define INT8_MIN (-127-1)
#define UINT8_MAX 255
#define INT16_MAX 32767
#define INT16_MIN (-32767-1)
#define UINT16_MAX 65535
#define INT32_MAX 2147483647
#define INT32_MIN (-2147483647-1)
#define UINT32_MAX 4294967295U
#define INT64_MAX 9223372036854775807LL
#define INT64_MIN (-9223372036854775807LL-1)
#define UINT64_MAX 18446744073709551615ULL
#define INTMAX_MAX INT64_MAX
#define INTMAX_MIN INT64_MIN
#define UINTMAX_MAX UINT64_MAX
#define SIZE_MAX UINT32_MAX
#define INTPTR_MIN INT32_MIN
#define INTPTR_MAX INT32_MAX
#define UINTPTR_MAX UINT32_MAX
#define UINT32_C(x) x##U
#define INT32_C(x) x
#define UINT64_C(x) x##ULL
#define INT64_C(x) x##LL
"""
    for name in ("errno.h", "fcntl.h", "stdio.h", "stdlib.h", "string.h", "unistd.h", "sys/ioctl.h"):
        headers[name] = (LIBC / name).read_text(encoding="ascii")
    for name in ("ctype.h", "getopt.h", "time.h", "dirent.h", "fcntl.h", "unistd.h",
                 "sys/types.h", "sys/stat.h"):
        # Select the same stat64, getdents64 and time32 layouts as xlib.o
        # without exposing the private XOS_PACMAN build macro in user code.
        text = (PM / name).read_text(encoding="ascii")
        text = text.replace("#ifdef XOS_PACMAN", "#if 1").replace("#ifndef XOS_PACMAN", "#if 0")
        headers[name] = text.replace(f'#include "../../../libc/include/{name}"', headers.get(name, ""))
    for path in sorted(AUTO.rglob("*.h")):
        name = path.relative_to(AUTO).as_posix()
        if name == "config.h":
            continue  # Only the application's own configuration is valid here.
        text = path.read_text(encoding="ascii")
        if "#include_next" in text:
            text = text.replace(f"#include_next <{name}>", headers[name])
            if "#include_next" in text:
                raise ValueError(f"unexpected header overlay: {name}")
        if name == "stdio.h":
            # TinyCC lacks Clang's object size builtin. The caller must
            # provide enough space, just as with any ordinary sprintf.
            text = text.replace("__builtin_object_size((buf), 1)", "((size_t)-1)")
        headers[name] = text
    for name, text in headers.items():
        guard = "XSDK_" + re.sub("[/.]", "_", name).upper()
        text = text.replace("#pragma once\n", "")
        yield "/ram/inc/" + name, f"#ifndef {guard}\n#define {guard}\n{text}\n#endif\n".encode("ascii")


def emit_headers(work):
    # One immutable table in xtcc avoids a RAMFS node and a 4 KiB block
    # per tiny header. tcc_open copies an entry into its ordinary input buffer.
    with (work / "sdk_headers.h").open("x", encoding="ascii", newline="\n") as out:
        names = []
        for i, (name, data) in enumerate(header_files(work)):
            names.append(name)
            out.write(f"static const unsigned char sdk_header{i}[] = {{\n")
            for start in range(0, len(data), 32):
                out.write(",".join(map(str, data[start:start+32])) + ",\n")
            out.write("};\n")
        out.write("static const struct sdk_file { const char *path; const unsigned char *data; "
                  "unsigned length; } sdk_files[] = {\n")
        for i, name in enumerate(names):
            out.write(f'  {{"{name}", sdk_header{i}, sizeof sdk_header{i}}},\n')
        out.write("};\n")
