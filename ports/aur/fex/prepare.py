# SPDX-License-Identifier: GPL-3.0-only
"""Adapt the audited fex.c. No upstream build scripts or local headers."""
import hashlib
import json
from pathlib import Path
import sys


def replace_block(src, begin, end, replacement):
    start = src.index(begin)
    stop = src.index(end, start)
    return src[:start] + replacement + src[stop:]


def prepare(source, output):
    raw = source.read_bytes()
    if hashlib.sha256(raw).hexdigest() != "e5c53e6ec314e7b6e1cb2f6e9c79751cca50032eaecb94b8a65d80ee4da62945":
        raise ValueError("Unreviewed fex.c")
    s = raw.decode("ascii")
    s = replace_block(s, "#ifdef NEED_SNPRINTF", "/* Options", "")
    s = s.replace("(64<<10)", "4097")
    s = replace_block(s, "  while (NULL != fgets", "    process_line(",
                      "  int len;\n  while ((len = fex_line(buf, sizeof buf)) >= 0) {\n")
    s = replace_block(s, "  printf(\"usage:", "\n}", r"""
  printf("usage: %s [-f file] selector ...\n", prog);
  printf("Space or single-byte separators. Examples: 1.1 :2 -1 :{1,-1} {1:3}\n"
         "4096 bytes per line. Regular expressions unavailable.\n");""")
    s = s.replace("  int length = 0;", "  (void)len;\n  int length = 0;")

    # Keep upstream token splitting, ranges, negative and nested selectors.
    # The small libc has no regex engine. Reject these expressions explicitly.
    s = s[:s.rindex("void apply_pattern_selector")]
    s = replace_block(s, "void apply_pattern_selector", "strlist_t* strlist_new", "")
    s = s.replace("    int use_regexp = 0;", "")
    s = replace_block(s, "      /* the current format char marks", "    } else {",
                      '      fex_die("regex selectors unavailable");\n')
    s = replace_block(s, "      if (use_regexp)", "\n    }\n",
                      "      apply_range_selector(field, tokens, buffer, results);")
    s = replace_block(s, "      asprintf(", "\n", "      fieldstr = fex_index(&format);")
    for i in (0, 1):
        s = s.replace(f"strtol(range->items[{i}], NULL, 10)", f"fex_number(range->items[{i}])")
    s = s.replace("long start, end;", "int start, end;").replace("%ld", "%d")
    s = replace_block(s, "  return strtok_r", "\n}", """
  char *tok;
  if (str) *last = str;
  do tok = strsep(last, sep); while (tok && !*tok);
  return tok;""")
    # Avoid advancing the cursor beyond the last NUL for empty fields.
    s = replace_block(s, "  int next_tok;", "\n}", """
  if (str) *last = str;
  return strsep(last, sep);""")

    # Bound expansion and reserve space for the separator and trailing NUL.
    s = s.replace("  list->items[list->nitems] =",
                  '  if (list->nitems >= 8192) fex_die("too many fields");\n  list->items[list->nitems] =')
    s = s.replace("if (len + nbuffer > buffer_size) {",
                  'if (len + nbuffer > 65535) fex_die("result too long");\n'
                  '      if (len + nbuffer + 2 > buffer_size) {')
    s = s.replace("    if (format[0] != ", "    buffer[nbuffer] = 0;\n    if (format[0] != ")
    port = Path(__file__).parent
    notice = (port / "LICENSE").read_text(encoding="ascii")
    notice += "\nModified for XilianOS: bounded line input, -f file, numeric selectors only.\n"
    notice += (port / "Apache-2.0").read_text(encoding="ascii")
    s += "\nconst char fex_license[] = " + json.dumps(notice) + ";\n"
    output.write_text(s, encoding="ascii", newline="\n")


if __name__ == "__main__":
    prepare(Path(sys.argv[1]), Path(sys.argv[2]))
