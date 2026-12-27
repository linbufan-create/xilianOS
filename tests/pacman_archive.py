# SPDX-License-Identifier: GPL-3.0-only
"""Exercise the standalone Linux i386 archive reader via WSL with Python tarfile."""
from io import BytesIO
import os
from pathlib import Path
import subprocess
import sys
import tarfile
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from build_pacman import compile_guest

# One process for all archives, to check field reset on repeated calls.
PROBE = r"""
#include "archive_port.h"
#include <stdio.h>
#include <unistd.h>
static struct pm_archive result;
int main(int argc, char **argv) {
  for (int i = 1; i < argc; ++i) {
    if (pm_read_archive(argv[i], &result)) {
      if (printf("invalid\n") < 0) return 1;
      continue;
    }
    if (printf("%s %s %s %u %u\n", result.name, result.version, result.file,
               result.mode, result.size) < 0) return 1;
    unsigned iout = 0;
    while (iout < result.size) {
      int n = write(1, result.data + iout, result.size - iout);
      if (n <= 0) return 1;
      iout += n;
    }
  }
  return 0;
}
"""


def compile_probe(out):
    port = ROOT / "ports/pacman"
    (out / "probe.c").write_text(PROBE, encoding="ascii")
    units = [out / "probe.c", port / "entry.s", port / "archive_port.c", port / "posix.c"]
    units += [ROOT / f"libc/{f}.c" for f in ("start", "string", "files", "stdio", "format")]
    return compile_guest(out, [(unit, []) for unit in units])


INFO = b"# test\npkgname = star-tool\npkgver = 1.2-3\narch = i386\n"
META = (".PKGINFO", INFO)
FILE = ("bin/star", b"payload\0")
DIR = ("bin/", b"", 0o755, tarfile.DIRTYPE)


def package(*entries):
    buf = BytesIO()
    with tarfile.open(fileobj=buf, mode="w", format=tarfile.USTAR_FORMAT) as archive:
        for name, data, *options in entries:
            entry = tarfile.TarInfo(name)
            entry.size = len(data)
            entry.mode = options[0] if options else 0o755
            if len(options) > 1:
                entry.type = options[1]
            archive.addfile(entry, BytesIO(data))
    return buf.getvalue()


def change_header(raw, offset, field):
    header = bytearray(raw[:512])
    header[offset:offset + len(field)] = field
    header[148:156] = b" " * 8
    header[148:156] = b"%06o\0 " % sum(header)
    return bytes(header) + raw[512:]


def cases():
    base = package(META, FILE)
    valid = b"star-tool 1.2-3 bin/star 493 8\npayload\0"
    invalid = b"invalid\n"
    yield "ordinary", base, valid
    yield "minimal end", base[:3072], valid
    yield "directory", package(DIR, FILE, META), valid
    yield "max archive", base.ljust(131072, b"\0"), valid
    yield "archive too big", base.ljust(131584, b"\0"), invalid
    name, version, leaf = "a"*23, "b"*21 + "-1", "x"*27
    exact = f"pkgname={name}\npkgver={version}\narch=any\n#".encode().ljust(2048, b"x")
    yield "field limits", package((".PKGINFO", exact), ("bin/"+leaf, b"ok")), (
        f"{name} {version} bin/{leaf} 493 2\nok".encode())
    for line in INFO.splitlines(keepends=True)[1:]:
        yield f"missing {line!r}", package((".PKGINFO", INFO.replace(line, b"")), FILE), invalid
    desc = INFO + b"pkgdesc = Demo\nurl = https://example.org/\nlicense = MIT\nsize = 8\n"
    yield "descriptive", package((".PKGINFO", desc), FILE), valid
    yield "any", package((".PKGINFO", INFO.replace(b"i386\n", b"any")), FILE), valid
    data = bytes(range(256)) * 256
    yield "64 KiB", package(META, ("bin/x", data, 0o644)), b"star-tool 1.2-3 bin/x 420 65536\n" + data
    yield "oversize", package(META, ("bin/x", data + b"x")), invalid
    for bad in (b"no-key", b"backup = bin/star", b"depend = abc", b"conflict = xyz",
                b"optdepend = a", b"unknown = x", b"pkgname = repeated", b"arch = any",
                b"pkgver = 2-1", b"#embedded\0", b"#" + b"x" * 2048):
        yield bad[:30], package((".PKGINFO", INFO + bad), FILE), invalid
    for old, new in ((b"i386", b"x86_64"), (b"star-tool", b"../star"),
                     (b"star-tool", b"a" * 24), (b"1.2-3", b"a" * 22 + b"-1"),
                     (b"1.2-3", b"1.2"), (b"1.2-3", b"1-1-1"), (b"1.2-3", b"1-x")):
        yield new, package((".PKGINFO", INFO.replace(old, new)), FILE), invalid
    for bad in ("/bin/a", "bin/..", "bin/../x", "bin//foo", "bin/a/b", "bin/a\\b",
                "bin/" + "a" * 28, "bin/-a", "bin/a b", ".INSTALL", "other/x"):
        yield bad, package(META, (bad, b"content")), invalid
    for kind in (tarfile.SYMTYPE, tarfile.LNKTYPE, tarfile.FIFOTYPE, tarfile.CHRTYPE):
        yield kind, package(META, ("bin/x", b"", 0o755, kind)), invalid
    for entries in ((META,), (FILE,), (META, META, FILE), (META, FILE, FILE),
                    (META, DIR, DIR, FILE), (META, FILE, (".INSTALL", b"x")),
                    (META, ("bin/x", b"x", 0o4755))):
        yield str(entries)[:60], package(*entries), invalid
    for offset, field in ((9, b"\0x"), (100, b"7x"), (124, b"77777777777\0"),
                          (124, b"\x80"), (157, b"x"), (257, b"wrong"), (263, b"99"), (345, b"../")):
        yield (offset, field), change_header(base, offset, field), invalid
    yield "checksum", b"P" + base[1:], invalid
    yield "padding", base[:1023] + b"!" + base[1024:], invalid
    yield "one end record", base[:2560], invalid
    yield "no end record", base[:2048], invalid
    yield "concatenated", base + base, invalid
    yield "partial block", base[:-1], invalid
    yield "truncated", base[:1536], invalid
    yield "reuse", base, valid


def main():
    (ROOT / "build").mkdir(exist_ok=True)
    with TemporaryDirectory(dir=ROOT / "build", prefix="obj_pmarchive_") as tmp:
        out = Path(tmp)
        image = compile_probe(out)
        files, checks = [], []
        for i, (case, blob, expected) in enumerate(cases()):
            name = f"{i}.pkg.tar"
            (out / name).write_bytes(blob)
            files.append(name)
            checks.append((case, expected))
        cmd = ["wsl.exe", "-d", "Ubuntu", "--cd", out, "--exec"] if os.name == "nt" else []
        result = subprocess.check_output([*cmd, "./" + image.name, *files], cwd=out)
        for case, expected in checks:
            if not result.startswith(expected):
                raise AssertionError(f"{case!r}: unexpected output {result[:48]!r}")
            result = result[len(expected):]
        if result:
            raise AssertionError("unexpected trailing output")
        print(f"XILIANOS PACMAN USTAR I386 PASS ({len(files)} cases)")


if __name__ == "__main__":
    main()
