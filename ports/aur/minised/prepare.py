# SPDX-License-Identifier: GPL-3.0-only
"""Verify minised 1.16 and adapt only the two C units and their private header."""
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import sys
import tarfile

RELEASE = "46e072d5d45c9fd3d5b268523501bbea0ad016232b2d3f366a7aad0b1e7b3f71"
MEMBERS = {
    "sed.h": "3ec7d410bc56e0f03fcb71e8156d4b7409fe68d5db1396533fe6747f225b9b53",
    "sedcomp.c": "18706782e259058055d2cf9cab21a81000df93bf26d0600fc14096b8810ab16d",
    "sedexec.c": "7aaa6da093560969ba3f08e0cf17a97a73476effc2c1dae8ac8623e9f4ab77a1",
}


def change(code, old, new, count=1):
    if code.count(old) != count:
        raise ValueError(f"Unexpected minised conversion site: {old}")
    return code.replace(old, new)


def compiler(code):
    code = change(code, "void die (", "_Noreturn void die (")
    # Keep the original expression compiler. Only accept command-line programs.
    code = change(code, "eargc-- <= 0", "eargc-- <= 1", 2)
    code = change(code, "p = *++eargv;", "p = *++eargv; sed_expression(p);")
    # An empty -e program must never reclassify its first input as code.
    code = change(code, "eflag = 1; compile();\t", "saw_e = 1; eflag = 1; compile();\t")
    code = change(code, "if (cmdp == cmds)\t", "if (cmdp == cmds && !saw_e)\t")
    code = change(code, "eargc\t= argc;", "int saw_e = 0; eargc = argc;")
    code = change(code, "fprintf(stdout, UFLAG,", "fprintf(stderr, UFLAG,")
    code = change(code, "UFLAG, eargv[0][1]);", "UFLAG, eargv[0][1]); return 2;")
    code = change(code, "cmpstk[bdepth++]", "if (bdepth >= MAXDEPTH) die(TMLBR); cmpstk[bdepth++]")
    code = change(code, "switch(cchar)", """if (cchar == 'r' || cchar == 'w' || cchar == 'W')
            sed_fail("file commands disabled");
        switch(cchar)""")
    code = change(code, "cp++;\t\t/* and execute a w command! */", 'sed_fail("file commands disabled");')
    code = change(code, "fp = ycomp(", "if (!*cp) die(CGMSG); fp = ycomp(")
    # Leave room for a complete expression, including a repeated final atom.
    code = change(code, "if (*cp == redelim)", """if (poolend - expbuf < 2 * RELIMIT) die(TMTXT);
        if (*cp == redelim)""")
    code = change(code, "if (fp > poolend)", "if (poolend - fp < RELIMIT)", 4)
    code = change(code, "p2-sp-1 < sizeof(cc)", "p2-sp-1 < (int)sizeof(cc)")
    return code


def executor(code):
    # Clang folds a variable shift-and-test to BT, absent on the compact CPU.
    code = change(code, "bits(c & 07)", "sed_bit[c & 7]", 2)
    code = "static const unsigned char sed_bit[8] = {1,2,4,8,16,32,64,128};\n" + code
    code = change(code, "extern int\tlast_line_used;", "extern short\tlast_line_used;")
    code = change(code, """if (freopen(file, "r", stdin) == NULL)
\t\t\tfprintf(stderr, "sed: can't open %s\\n", file);""",
                  "sed_open(file);")
    code = change(code, """if ((c = fgetc(stdin)) != EOF)
\t\t\tungetc (c, stdin);
\t\t  else {""", "if ((c = sed_peek()) == EOF) {")
    # Do not advance past the terminating NUL during zero-width matches.
    code = change(code, "if (loc2 - loc1 == 0) {",
                  "if (loc2 == loc1) { if (loc2 >= spend) return FALSE;")
    code = change(code, "if (loc2i && loc1 == loc2i && loc2 - loc1 == 0) {",
                  "if (loc2i && loc1 == loc2i && loc2 == loc1) { if (loc2 >= spend) return ret;")
    code = change(code, "while(memcmp(bbeg, lp, ct) == 0)",
                  "if (!ct) continue; while (ct <= spend - lp && memcmp(bbeg, lp, ct) == 0)")
    code = change(code, "if (memcmp(bbeg, lp, ct) == 0)",
                  "if (ct <= spend - lp && memcmp(bbeg, lp, ct) == 0)")
    # Text expansion must stop at the buffer limit, not just print a warning.
    code = change(code, "genbuf[GENSIZ]", "genbuf[GENSIZ+1]")
    code = change(code, "holdsp[MAXHOLD]", "holdsp[MAXHOLD+1]")
    code = change(code, "fprintf(stderr, LTLMSG);", "{ fputs(LTLMSG, stderr); exit(2); }", 3)
    code = change(code, "*aptr++ = ipc;", """if (aptr >= appends + MAXAPPENDS - 1)
            sed_fail("too many appends");
        *aptr++ = ipc;""", 2)
    code = change(code, "*spend++ = '\\n';", """if (spend >= linebuf + MAXBUF - 1)
            sed_fail("line too long");
        *spend++ = '\\n';""", 2)
    code = change(code, "p2[(unsigned char)*p1]", "((unsigned char)*p1 < 128 ? p2[(unsigned char)*p1] : *p1)")
    return code


def prepare(archive, dest):
    with archive.open("rb") as stream:
        data = stream.read(31067 + 1)
    if sha256(data).hexdigest() != RELEASE:
        raise ValueError("Expected unmodified minised-1.16.tar.gz SHA256")
    with tarfile.open(fileobj=BytesIO(data), mode="r:gz") as tar:
        for name, digest in MEMBERS.items():
            item = tar.getmember("minised-1.16/" + name)
            if not item.isreg():
                raise ValueError("Expected a regular source file")
            src = tar.extractfile(item).read()
            if sha256(src).hexdigest() != digest:
                raise ValueError(f"Unexpected minised {name} SHA256")
            if name == "sedcomp.c":
                src = compiler(src.decode("ascii")).encode("ascii")
            if name == "sedexec.c":
                src = executor(src.decode("ascii")).encode("ascii")
            with (dest / name).open("xb") as out:
                out.write(src)


if __name__ == "__main__":
    prepare(Path(sys.argv[1]), Path(sys.argv[2]))
