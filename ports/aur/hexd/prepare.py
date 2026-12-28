# SPDX-License-Identifier: GPL-3.0-only
"""Verify FireyFly/hexd v1.1.0, then adapt an isolated build copy."""
from hashlib import sha256
from pathlib import Path
import sys

SOURCE = "983dcf5fd729bad33d90c9f611cbfdef441e6c77030a7439a6683b459fb9360c"
NOTICE = "1b4b574e7d002e2fa89f82922b59186fd8194cc4c2e75cc61448c6cffec74dd7"


def change(code, before, after):
    if code.count(before) != 1:
        raise ValueError(f"Unexpected hexd conversion site: {before}")
    return code.replace(before, after)


def prepare(source, dest):
    with source.open("rb") as f:
        data = f.read(7512 + 1)
    if sha256(data).hexdigest() != SOURCE:
        raise ValueError("Expected unmodified hexd 1.1.0 hexd.c")
    license_data = Path(__file__).with_name("LICENSE").read_bytes().replace(b"\r\n", b"\n")
    if sha256(license_data).hexdigest() != NOTICE:
        raise ValueError("Unexpected hexd MIT notice")

    # Preserve upstream UTF-8 display strings as exact bytes on all hosts.
    code = "".join(chr(b) if b < 128 else f"\\{b:03o}" for b in data)
    code = change(code, "#include <err.h>", "")
    code = change(code, "#include <inttypes.h>", "")
    code = change(code, "option_groupsize = atol(optarg)", "option_groupsize = hexd_width(optarg, 0)")
    code = change(code, "option_columns = atol(optarg)", "option_columns = hexd_width(optarg, 1)")
    code = change(code, "res.end += res.start;", """if (res.end > INT32_MAX - res.start)
      errx(1, "range too large");
    res.end += res.start;""")

    # Bound the last read to the requested half-open range. Never compare the
    # unused tail of a partial line or advance a signed file offset past 2 GiB.
    code = change(code, "off_t offset = option_range.start; offset < option_range.end",
                  "unsigned offset = option_range.start; offset < (unsigned)option_range.end")
    code = change(code, """off_t read = offset - option_range.start;
    size_t n = fread(line, 1, option_columns, f);""", """size_t want = option_columns;
    if (option_range.end != -1) want = MIN(want, (unsigned)option_range.end - offset);
    size_t n = fread(line, 1, want, f);
    if (n && offset > INT32_MAX) errx(1, "input too large");""")
    code = change(code, """&& memcmp(line, prev_line, option_columns) == 0
          && n == option_columns""", """&& n == option_columns
          && memcmp(line, prev_line, option_columns) == 0""")
    code = change(code, "intmax_t offset = option_range.start + read;", "")
    code = change(code, '"%5jx%03jx"', '"%5x%03x"')

    # A malformed token must not dereference a missing '=' or pass arbitrary
    # terminal escape sequences through the color variable or its diagnostics.
    code = change(code, """if (value == NULL) warnx("no '=' found in HEXD_COLORS property '%s'", p);""",
                  """if (!value || !hexd_sgr(value + 1)) {
        warnx("invalid HEXD_COLORS property");
        continue;
      }""")
    code = change(code, """warnx("unknown HEXD_COLORS property '%s'", key);""",
                  'warnx("unknown HEXD_COLORS property");')
    # Include the MIT notice in a standalone ELF, even outside the package.
    notice = "".join(f"\\{b:03o}" for b in license_data)
    code += f'\nconst char hexd_license[] = "{notice}";\n'
    with dest.open("xb") as f:
        f.write(code.encode("ascii"))


if __name__ == "__main__":
    prepare(Path(sys.argv[1]), Path(sys.argv[2]))
