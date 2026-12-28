# SPDX-License-Identifier: GPL-3.0-only
"""Adapt the pinned bgrep 1.0 sources without executing autoconf or gnulib."""
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import sys
import tarfile

RELEASE = "ba5ddae672e84bf2d8ce91429a4ce8a5e3a154ee7e64d1016420f7dc7481ec0a"
MEMBERS = {
    "bgrep.c": "32ff50d623de630d6db606b1deedba8c7b7980e70ea2ea86c1432f7ab3ba42fe",
    "bgrep.h": "b53d7f996f772cd65fdf26ef82692c11c13beeeabb950c9abdda94fba01a3da0",
    "byte_pattern.c": "d52a6d598dc93328cd4653f7291604eeed4d3ca453d31eaddb630ee24f538595",
    "print_output.c": "04b5f0e4597bf68c73c86ac6f01aa93a16e879f7852d5e01184d241f3523914d",
}


def header(s):
    # The compact Linux ABI uses signed 32-bit off_t, with bounded counts.
    s = s[s.index("#ifndef STRPREFIX"):]
    s = "#ifndef BGREP_H\n#define BGREP_H\n" + s
    s = s.replace("uintmax_t skip_to", "off_t skip_to")
    return s.replace("uintmax_t", "unsigned")


def pattern(s):
    # Limit the multiplier before using it in a size calculation or a VLA.
    s = s[s.index("#undef END_MULTIPLIER_CHARS"):]
    s = s.replace("uintmax_t", "unsigned")
    s = s.replace("char multiplier[mult_len + 1];", """if (mult_len > 31) {
            error(0, 0, "multiplier too long");
            goto CLEANUP;
        }
        char multiplier[32];""")
    s = s.replace("if (num_bytes > ptr->len) {", """if (!num_bytes || num_bytes > ptr->len ||
            repeat > (BG_LIMIT - ptr->len) / num_bytes) {""")
    s = s.replace('"Cannot repeat %z bytes of a pattern that is only %z long", num_bytes, ptr->len',
                  '"invalid or oversized group"')
    # A repeated group may leave a non-aligned capacity. Permit a final
    # literal to fill it up to, but never beyond, the configured limit.
    s = s.replace("byte_pattern_reserve(ptr, ptr->capacity + MIN_REALLOC);",
                  """if (ptr->len >= BG_LIMIT) error(RESULT_ERROR, 0, "pattern too long");
        byte_pattern_reserve(ptr, MIN(BG_LIMIT, ptr->capacity + MIN_REALLOC));""")
    # Avoid the unused assignment in the upstream growth expression.
    return s.replace("? new_len = ptr->len", "? ptr->len")


def search(s):
    # Keep upstream overlapping byte matching, offset tracking and skip.
    # Use the local option parser and read-only regular files, no recursion.
    notice = s[:s.index('#include "config.h"')]
    s = s[s.index("off_t skip("):s.index("int recurse(")]
    s = s.replace("begin_match(filename);", """if (params.print_mode == XXD_DUMP &&
            params.bytes_after && lseek(fd, 0, SEEK_CUR) < 0)
            error(RESULT_ERROR, 0, "context needs seekable input");
        begin_match(filename);""")
    s = s.replace("MIN(n, sizeof(buf))", "MIN((size_t)n, sizeof(buf))")
    s = s.replace("%jx", "%x").replace("(intmax_t) file_offset", "(unsigned) file_offset")
    s = s.replace("MIN(readp-buf,", "MIN((size_t)(readp-buf),")
    s = s.replace("buf + search_size - lenm1", "buf + params.bytes_before + search_size - lenm1")
    s = s.replace("const unsigned char *match =", """if (file_offset > INT32_MAX - 2 * BG_LIMIT)
            error(RESULT_ERROR, 0, "offset too large");
        const unsigned char *match =""")
    s = s.replace("print_before(readp-before,", "print_before((const char *)(readp-before),")
    s = s.replace("print_match(match,", "print_match((const char *)match,")
    # -c must print 0 even if the file is shorter than the pattern.
    s = s.replace("\tflush_match();\nCLEANUP:", "CLEANUP:\n\tif (result != RESULT_ERROR) flush_match();")
    return notice + "enum { INITIAL_BUFSIZE = 2048 };\n" + s


def printer(s):
    s = s[s.index("#undef HEX_DIGIT"):]
    s = s.replace("unsigned long match_count", "unsigned match_count").replace("%ld", "%u")
    s = s.replace("jx", "x").replace("(intmax_t) file_offset", "(unsigned) file_offset")
    s = s.replace("MIN(len, last_offset-file_offset)", "MIN(len, (size_t)(last_offset-file_offset))")
    s = s.replace('printf("%.*s  %s\\n", space_count, "                                        ", human_text);',
                  """while (space_count-- > 0) putchar(' ');
    printf("  %s\\n", human_text);""")
    # Context requires a seekable input. Do not misreport truncated context
    # on a pipe, or turn a negative read result into an unsigned length.
    s = s[:s.index("                perror(")] + """                error(RESULT_ERROR, errno, "context needs seekable input");
        }

""" + s[s.index("        char buf[INITIAL_BUFSIZE]"):]
    s = s.replace("if (bytes_to_read < 0)", "if (bytes_read < 0)")
    s = s.replace("print_xxd(buf, bytes_read,", "if (!bytes_read) break;\n        print_xxd(buf, bytes_read,")
    return s.replace("file_offset += read_chunk;", "file_offset += bytes_read;").replace(
        "bytes_to_read -= read_chunk;", "bytes_to_read -= bytes_read;")


def prepare(archive, dest):
    with archive.open("rb") as stream:
        data = stream.read(29035 + 1)
    if sha256(data).hexdigest() != RELEASE:
        raise ValueError("Expected unmodified bgrep-1.0.tar.gz SHA256")
    transforms = {"bgrep.h": header, "bgrep.c": search, "byte_pattern.c": pattern,
                  "print_output.c": printer}
    with tarfile.open(fileobj=BytesIO(data), mode="r:gz") as tar:
        for name, digest in MEMBERS.items():
            item = tar.getmember("bgrep-bgrep-1.0/src/" + name)
            if not item.isreg():
                raise ValueError("Expected a regular source file")
            src = tar.extractfile(item).read()
            if sha256(src).hexdigest() != digest:
                raise ValueError(f"Unexpected bgrep {name} SHA256")
            code = transforms[name](src.decode("ascii"))
            if name.endswith(".c"):
                code = '#include "compat.h"\n' + code
            if name == "bgrep.c":
                notice = Path(__file__).with_name("LICENSE").read_text(encoding="ascii")
                code += "\nconst char bgrep_license[] = " + json.dumps(notice) + ";\n"
            with (dest / name).open("xb") as out:
                out.write(code.encode("ascii"))


if __name__ == "__main__":
    prepare(Path(sys.argv[1]), Path(sys.argv[2]))
