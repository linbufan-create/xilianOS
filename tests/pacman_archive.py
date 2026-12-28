# SPDX-License-Identifier: GPL-3.0-only
"""Exercise the standalone Linux i386 archive reader via WSL with tarfile and zlib."""
from io import BytesIO
import os
from pathlib import Path
import subprocess
import sys
import tarfile
from tempfile import TemporaryDirectory
import zlib

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from build_pacman import archive_units, compile_guest

# One process for all archives, to check field reset on repeated calls.
PROBE = r"""
#include "archive_port.h"
#include <stdio.h>
#include <string.h>
#include <unistd.h>
static struct pm_archive result;
int main(int argc, char **argv) {
  // The database reader passes untrimmed strings to the same helpers.
  struct pm_deps deps;
  deps.count = 0;
  if (pm_add_dep(&deps, "core-lib>=2") || pm_depends_on_self(&deps, "core") ||
      !pm_depends_on_self(&deps, "core-lib") || !pm_add_dep(&deps, "core-lib<4") ||
      !pm_add_dep(&deps, " xyz") || !pm_add_dep(&deps, "xyz ") ||
      deps.count != 1 || strcmp(deps.items[0], "core-lib>=2")) return 1;
  for (int i = 1; i < argc; ++i) {
    if (pm_read_archive(argv[i], &result)) {
      if (printf("invalid\n") < 0) return 1;
      continue;
    }
    if (result.deps.count > PM_MAX_DEPS) return 1;
    for (unsigned k = 0; k < result.deps.count; ++k)
      if (printf("depend %s\n", result.deps.items[k]) < 0) return 1;
    if (!result.count || result.count > PM_MAX_FILES) return 1;
    unsigned total = 0, end = 0;
    for (unsigned j = 0; j < result.count; ++j) {
      const struct pm_entry *file = &result.entries[j];
      if (!file->size || file->offset >= sizeof result.data ||
          file->size > sizeof result.data - file->offset) return 1;
      unsigned limit = file->offset + file->size;
      for (unsigned k = 0; k < j; ++k) {
        const struct pm_entry *other = &result.entries[k];
        if (other->offset < limit && file->offset < other->offset + other->size) return 1;
      }
      total += file->size;
      if (limit > end) end = limit;
      if (printf("%s %s %s %u %u\n", result.name, result.version, file->file,
                 file->mode, file->size) < 0) return 1;
      unsigned iout = 0;
      while (iout < file->size) {
        int n = write(1, result.data + file->offset + iout, file->size - iout);
        if (n <= 0) return 1;
        iout += n;
      }
    }
    if (end != total || result.size != total) return 1; // No holes in the shared payload buffer.
  }
  return 0;
}
"""


def compile_probe(out):
    port = ROOT / "ports/pacman"
    (out / "probe.c").write_text(PROBE, encoding="ascii")
    units = [out / "probe.c", port / "entry.s", port / "posix.c"]
    units += [ROOT / f"libc/{f}.c" for f in ("start", "string", "heap", "files", "stdio", "format")]
    return compile_guest(out, [(unit, []) for unit in units] + archive_units())


INFO = b"# test\npkgname = star-tool\npkgver = 1.2-3\narch = i386\n"
PAYLOAD_LIMIT = 96 * 1024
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


def member(data, level=9, strategy=zlib.Z_DEFAULT_STRATEGY):
    codec = zlib.compressobj(level=level, wbits=31, strategy=strategy)
    return codec.compress(data) + codec.flush()


def metadata(stream, flags, fields=b""):
    # RFC 1952 section 2.3.1. FHCRC uses the low 16 bits of the header CRC32.
    header = stream[:3] + bytes([flags]) + stream[4:10] + fields
    if flags & 2:
        header += (zlib.crc32(header) & 0xffff).to_bytes(2, "little")
    tagged = header + stream[10:]
    if zlib.decompress(tagged, 31) != zlib.decompress(stream, 31):
        raise AssertionError("gzip fixture changed its payload")
    return tagged


def gzip_cases(base, valid, invalid):
    stored = member(base, level=0)
    fixed = member(base, strategy=zlib.Z_FIXED)
    dynamic = member(base)
    for kind, blob in enumerate((stored, fixed, dynamic)):
        # Assert actual BTYPE bits so a compressor heuristic cannot silently
        # turn the dynamic Huffman test into a second fixed Huffman test.
        if blob[3] or ((blob[10] >> 1) & 3) != kind:
            raise AssertionError(f"unexpected gzip fixture for BTYPE {kind}")
        yield f"gzip BTYPE {kind}", blob, valid

    extra = b"\x08\x00XL\x04\x00test"
    name, comment = b"demo.pkg.tar\0", b"XilianOS\0"
    for flag, field in ((1, b""), (2, b""), (4, extra), (8, name), (16, comment)):
        yield f"gzip flag {flag}", metadata(dynamic, flag, field), valid
    tagged = metadata(dynamic, 31, extra + name + comment)
    yield "gzip all flags", tagged, valid
    # An exact size limit and one byte over, with independently valid streams.
    padded = member(base.ljust(131072 - 512, b"\0"), level=0)
    fill = b"x" * (131072 - len(padded) - 1)
    yield "gzip max input", metadata(padded, 16, fill + b"\0"), valid
    yield "gzip oversized input", metadata(padded, 16, fill + b"x\0"), invalid
    yield "gzip max output", member(base.ljust(131072, b"\0")), valid
    yield "gzip oversized output", member(base.ljust(131584, b"\0")), invalid
    for size in (65536, PAYLOAD_LIMIT):
        data = bytes(range(256)) * (size // 256)
        large = package(META, ("bin/x", data, 0o644))
        for level in (0, 9):
            yield f"gzip {size} bytes level {level}", member(large, level), (
                f"star-tool 1.2-3 bin/x 420 {size}\n".encode() + data)

    yield "empty input", b"", invalid
    yield "gzip empty output", member(b""), invalid
    yield "gzip concatenated", dynamic + fixed, invalid
    yield "gzip trailing byte", dynamic + b"\0", invalid
    yield "gzip trailing deflate byte", dynamic[:-8] + b"\0" + dynamic[-8:], invalid
    for n in (2, 9, 10, 17, len(dynamic) - 1):
        yield f"gzip truncated {n}", dynamic[:n], invalid
    for case, blob, offset in (("magic", dynamic, 1), ("method", dynamic, 2),
                               ("header CRC", tagged, 4), ("CRC32", dynamic, -8),
                               ("ISIZE", dynamic, -4), ("stored NLEN", stored, 13)):
        bad = bytearray(blob)
        bad[offset] ^= 1
        yield "gzip " + case, bytes(bad), invalid
    # Force the inflater to see a smaller or larger output bound while ISIZE
    # still passes the initial alignment and range checks.
    for claimed in (len(base) - 512, len(base) + 512, 0xfffffe00):
        yield f"gzip ISIZE {claimed}", dynamic[:-4] + claimed.to_bytes(4, "little"), invalid
    for flag in (32, 64, 128):
        yield f"gzip reserved {flag}", dynamic[:3] + bytes([flag]) + dynamic[4:], invalid
    for flag, tail in ((4, b"\xff\xff"), (8, b"missing"), (16, b"missing")):
        yield f"gzip unterminated {flag}", dynamic[:3] + bytes([flag]) + dynamic[4:10] + (
            tail + b"!" * 16 + dynamic[-8:]), invalid
    for case, body in (("reserved block", b"\x07"), ("bad dynamic tree", b"\x05\xff\xff"),
                       ("missing block", b""), ("truncated stream", dynamic[10:-10])):
        yield "gzip " + case, dynamic[:10] + body + dynamic[-8:], invalid
    yield "gzip bad tar checksum", member(b"P" + base[1:]), invalid
    yield "gzip tar traversal", member(package(META, ("bin/../x", b"x"))), invalid
    yield "gzip incomplete tar", member(base[:2560]), invalid
    yield "gzip reused decoder", dynamic, valid


def multi_cases(invalid):
    def expected(files):
        return b"".join(f"star-tool 1.2-3 {name} {mode} {len(data)}\n".encode() + data
                        for name, data, mode in sorted(files))

    def sized(value):
        return ".PKGINFO", INFO + f"size = {value}\n".encode()

    # Mixed modes, shared prefixes, non-aligned lengths and binary bytes make
    # any failure to keep filename, byte range and mode together observable.
    mixed = [("bin/z", b"xyz", 0o755), ("bin/A2", b"\0a", 0o644),
             ("bin/A", b"\xff", 0o755), ("bin/a", b"abcdef", 0o644)]
    pair = [("bin/two", b"x" * 512, 0o755), ("bin/one", b"y" * 513, 0o644)]
    yield "two at block boundary", package(sized(1025), *pair), expected(pair)
    yield "different files", package(META, *mixed), expected(mixed)
    yield "size last", package(DIR, *mixed, sized(12)), expected(mixed)
    yield "size first", package(sized(12), *reversed(mixed)), expected(mixed)
    yield "size between", package(mixed[0], sized(12), *mixed[1:]), expected(mixed)
    maximum = [(f"bin/{i}", bytes([i]) * (PAYLOAD_LIMIT // 8), 0o755) for i in range(8, 0, -1)]
    yield "max files and bytes", package(sized(PAYLOAD_LIMIT), *maximum), expected(maximum)
    yield "too many files", package(META, *mixed, *maximum[:4], FILE), invalid
    too_big = b"x" * (PAYLOAD_LIMIT + 1 - len(FILE[1]))
    yield "aggregate overflow", package(META, ("bin/big", too_big), FILE), invalid
    yield "duplicate across files", package(META, *mixed, ("bin/A2", b"other")), invalid
    yield "empty file", package(META, ("bin/zero", b"")), invalid
    yield "reserved file", package(META, ("bin/pacman", b"other")), invalid
    for name, data, mode, kind in (
            ("bin/../x", b"x", 0o755, tarfile.REGTYPE),
            ("bin/pacman", b"x", 0o755, tarfile.REGTYPE),
            ("bin/empty", b"", 0o755, tarfile.REGTYPE),
            ("bin/unsafe", b"x", 0o4755, tarfile.REGTYPE),
            ("bin/link", b"", 0o755, tarfile.SYMTYPE)):
        yield "unsafe second " + name, package(META, FILE, (name, data, mode, kind)), invalid
    for size in ("", "0", "-12", "+12", "12x", "11", "13", "65537", "4294967308", "12\nsize = 12"):
        yield "invalid size " + size, package(sized(size), *mixed), invalid


def dependency_cases(valid, invalid):
    def bundle(specs, first=False):
        records = b"".join(f"depend = {spec}\n".encode() for spec in specs)
        info = records + INFO if first else INFO + records
        return package((".PKGINFO", info), FILE)

    # Keep the exact input order and test both the 23+2+23 and count limits.
    longest = "n" * 23 + "<=" + "v" * 21 + "-1"
    full = ["tools", "abc>=1.2", "abc-tools", "z>1-2", "libX=1.0-1",
            "abc2<3", "x.y_+8<=rc1", longest]
    for specs in (["abc"], ["star", "star-tool-extra=3", "foo.software"], full):
        prefix = b"".join(f"depend {spec}\n".encode() for spec in specs)
        yield f"literal dependencies {specs}", bundle(specs, first=len(specs) > 1), prefix + valid
    yield "ninth dependency", bundle(full + ["ninth"]), invalid
    yield "duplicate dependency", bundle(["abc", "xyz", "abc"]), invalid
    yield "duplicate constrained", bundle(["x>=2", "x<4"]), invalid
    yield "duplicate plain and constrained", bundle(["x", "x=2"]), invalid
    yield "self before name", bundle(["star-tool>=1.0"], first=True), invalid
    for bad in ("", "star-tool", "star-tool=1", "abc=1:2", "-abc", ".hidden", "abc def",
                "/bin/x", "abc !=2", "abc|def", "libxyz.so", "libxyz.so=2-32", "libxyz.so.2",
                "lib:libxyz.so.2", "a >1", "a= 1", "a\t=2", "a==1", "a=>2", "a=<3", "a>>1",
                "a<>1", "a<=", "a>=-1", "abc=1-", "abc=x-r", "abc=1-2-3", "a=1.0~=2",
                "n" * 24, "a=" + "v" * 24, "n" * 23 + ">=" + "v" * 24):
        yield f"invalid dependency {bad!r}", bundle([bad]), invalid
    for field in ("optdepend", "provides", "conflict", "replaces"):
        yield field, package((".PKGINFO", INFO + f"{field} = abc\n".encode()), FILE), invalid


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
    yield "max desc", package((".PKGINFO", INFO + b"pkgdesc = " + b"x"*127), FILE), valid
    for bad in (b"", b"x"*128, b"a\tb", b"z\x7f", b"bad\xff", b"x\npkgdesc = y"):
        yield "bad desc", package((".PKGINFO", INFO + b"pkgdesc = " + bad), FILE), invalid
    yield "any", package((".PKGINFO", INFO.replace(b"i386\n", b"any")), FILE), valid
    data = bytes(range(256)) * 256
    yield "64 KiB", package(META, ("bin/x", data, 0o644)), b"star-tool 1.2-3 bin/x 420 65536\n" + data
    data = bytes(range(256)) * (PAYLOAD_LIMIT // 256)
    yield "96 KiB", package(META, ("bin/x", data, 0o644)), b"star-tool 1.2-3 bin/x 420 98304\n" + data
    oversize = package(META, ("bin/x", data + b"x"))
    yield "oversize", oversize, invalid
    yield "gzip oversize", member(oversize), invalid
    for bad in (b"no-key", b"backup = bin/star", b"depend = abc>=", b"conflict = xyz",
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
    yield from gzip_cases(base, valid, invalid)
    for case, raw, expected in multi_cases(invalid):
        yield case, raw, expected
        yield "gzip " + case, member(raw), expected
    for case, raw, expected in dependency_cases(valid, invalid):
        yield case, raw, expected
        yield "gzip " + case, member(raw), expected
    yield "back to one file", base, valid


def main():
    (ROOT / "build").mkdir(exist_ok=True)
    with TemporaryDirectory(dir=ROOT / "build", prefix="obj_pmarchive_") as tmp:
        out = Path(tmp)
        image = compile_probe(out)
        files, checks = [], []
        for i, (case, blob, expected) in enumerate(cases()):
            name = f"{i}.pkg.tar" + (".gz" if blob.startswith(b"\x1f\x8b") else "")
            (out / name).write_bytes(blob)
            files.append(name)
            checks.append((case, expected))
        cmd = ["wsl.exe", "-d", "Ubuntu", "--cd", out, "--exec"] if os.name == "nt" else []
        result = subprocess.check_output([*cmd, "./" + image.name, *files], cwd=out)
        pos = 0
        for case, expected in checks:
            if not result.startswith(expected, pos):
                raise AssertionError(f"{case!r}: unexpected output {result[pos:pos+48]!r}")
            pos += len(expected)
        if pos != len(result):
            raise AssertionError("unexpected trailing output")
        print(f"XILIANOS PACMAN USTAR I386 PASS ({len(files)} cases)")


if __name__ == "__main__":
    main()
