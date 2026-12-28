# SPDX-License-Identifier: GPL-3.0-only
"""Verify dbro/csvquote at baf37fa4cccc656282551db4ea7ce4ec6b9c318e."""
from hashlib import sha256
from pathlib import Path
import sys

SOURCE = "a723211bafd8ac545e4ce1ae72cc06118683466e17ba115cd367f99091a31a84"
NOTICE = "80b20b52f1c5466d551b0646a7b3bc33d3832b7944f32858eccc48802bb05d93"


def change(code, before, after):
    if code.count(before) != 1:
        raise ValueError(f"Unexpected csvquote conversion site: {before}")
    return code.replace(before, after)


def prepare(source, dest):
    with source.open("rb") as f:
        data = f.read(5476 + 1)
    if sha256(data).hexdigest() != SOURCE:
        raise ValueError("Expected unmodified csvquote.c from baf37fa")
    notice = Path(__file__).with_name("LICENSE.md").read_bytes().replace(b"\r\n", b"\n")
    if sha256(notice).hexdigest() != NOTICE:
        raise ValueError("Unexpected csvquote MIT notice")

    # Local diagnostics replace dbg.h, so no header in the download directory
    # can be selected. Keep the upstream state machine and byte tables intact.
    code = change(data.decode("ascii"), '#include "dbg.h"', "")
    code = change(code, "switch (*c)", "(void)quotechar;\n    switch (*c)")
    code = change(code, "argv[optind]);", "argv[i]);")
    code = change(code, '"Failed to write %zu bytes\\n", nbytes',
                  '"failed to write %u bytes", (unsigned)nbytes')
    code = change(code, "    return 0;\n\nerror:",
                  '    check(!ferror(in), "read failed");\n    return 0;\n\nerror:')

    # The standalone executable travels without a filesystem license directory.
    literal = "".join(f"\\{b:03o}" for b in notice)
    code += f'\nconst char csvquote_license[] = "{literal}";\n'
    with dest.open("xb") as f:
        f.write(code.encode("ascii"))


if __name__ == "__main__":
    prepare(Path(sys.argv[1]), Path(sys.argv[2]))
