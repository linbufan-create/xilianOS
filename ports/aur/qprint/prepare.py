# SPDX-License-Identifier: GPL-3.0-only
"""Pin qprint 1.1 and update only the isolated C file used for this build."""
from hashlib import sha256
from pathlib import Path
import sys

SOURCE = "762f21af710c2f6e48dfb7d897d046f4d9b7b5fea6fd6d2086a495214049c09c"
NOTICE = "3bd4089942977a357fed0d3c84b6ea877000c20c7c344c2feabf4b10db9f7495"


def change(code, before, after, count=1):
    if code.count(before) != count:
        raise ValueError(f"Unexpected qprint conversion site: {before}")
    return code.replace(before, after)


def prepare(source, dest):
    with source.open("rb") as f:
        data = f.read(13836 + 1)
    if sha256(data).hexdigest() != SOURCE:
        raise ValueError("Expected unmodified qprint 1.1 qprint.c")
    notice = Path(__file__).with_name("COPYING").read_bytes().replace(b"\r\n", b"\n")
    if sha256(notice).hexdigest() != NOTICE:
        raise ValueError("Unexpected qprint public-domain notice")

    # Use the local option table instead of guessing long options from
    # their first letter. The port has a single output stream (stdout).
    code = change(data.decode("ascii"), '#include "config.h"', "")
    code = change(code, 'getopt(argc,argv,"bdeinpu-:")', 'qp_options(argc,argv)')
    # getopt_long has already resolved every long option. Drop the unused
    # fallback cases which assume the short option '-' carries an argument.
    code = change(code, code[code.index("if(opt=='-'){"):code.index("switch(opt){")], "")
    code = change(code, code[code.index("case'E':"):code.index("case'H':")], "")
    # Document the reduced output interface. One help string also avoids
    # carrying a separate printf call for every line on the board.
    start = code.index("static void usage(void)")
    stop = code.index("/*:49*//*51:*/")
    code = change(code, code[start:stop], r"""static void usage(void)
{
    puts("qprint 1.1 - Quoted-Printable by John Walker\n"
         "Usage: qprint (-e | -d) [options] [infile] (stdout only)\n"
         "  -e --encode     -d --decode     -b --binary\n"
         "  -i --ebcdic     -p --paranoid   -n --noerrcheck\n"
         "  -u --help          --version       --copyright");
}
""")
    code = change(code, "This program is in the public domain.",
                  "Original qprint is in the public domain. XilianOS runtime: GPL-3.0-only.")

    # The i386 formatter handles unsigned 32-bit positions. Remember the
    # escape start before consuming bytes, including a truncated final pair.
    code = change(code, "typedef unsigned long long file_address_type;",
                  "typedef unsigned file_address_type;")
    code = change(code, '#define FILE_ADDRESS_FORMAT_LENGTH "ll"',
                  '#define FILE_ADDRESS_FORMAT_LENGTH ""')
    code = change(code, "int ch,ch1,ch2;", "int ch,ch1,ch2;\nunsigned escape_start;")
    code = change(code, "case ASCII_EQUAL_SIGN:", "case ASCII_EQUAL_SIGN:\nescape_start= decode_input_stream_position-1;")
    code = change(code, "decode_input_stream_position-3", "escape_start", 4)
    # The extra byte of a CRLF or LFCR pair is consumed by lookahead,
    # outside read_decode_character. Keep offsets in original input bytes.
    code = change(code, "if(chn==ch){\nungetc(chn,fi);\n}",
                  "if(chn==ch){\nungetc(chn,fi);\n}else if(decoding) ++decode_input_stream_position;", 3)
    # Invalid hex yields EOF. Skip the malformed octet instead of shifting
    # a negative value or outputting a byte invented from a missing nybble.
    code = change(code, "decode_errors++;\n}\nch= (n1<<4)|n2;",
                  "decode_errors++;\ncontinue;\n}\nch= (n1<<4)|n2;")
    literal = "".join(f"\\{b:03o}" for b in notice)
    code += f'\nconst char qprint_license[] = "{literal}";\n'
    with dest.open("xb") as f:
        f.write(code.encode("ascii"))


if __name__ == "__main__":
    prepare(Path(sys.argv[1]), Path(sys.argv[2]))
