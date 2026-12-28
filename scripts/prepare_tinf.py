# SPDX-License-Identifier: GPL-3.0-only
"""Prepare a bounded, freestanding tinf 1.2.1 in a private build directory."""
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import tarfile
import tempfile
from urllib.request import urlopen

BUILD = Path(__file__).resolve().parents[1] / "build"
REV = "9929246b87f0946b124cfa2a89894b8943b0b072"
URL = f"https://codeload.github.com/jibsen/tinf/tar.gz/{REV}"
CACHE = "tinf-1.2.1.tar.gz"
SIZE = 30374
DIGEST = "7bd54db053e9cd9290cd28a6a4250ea8d4cc3f2e2598da29387e4ea2b956f2e3"
FILES = ("LICENSE", "src/tinf.h", "src/crc32.c", "src/tinfgzip.c", "src/tinflate.c")


def change(source, old, new):
    if source.count(old) != 1:
        raise ValueError(f"unexpected tinf source near {old!r}")
    return source.replace(old, new)


def freestanding(data):
    """Keep upstream preconditions as runtime checks without hosted assert.h."""
    text = data.decode("ascii")
    text = change(text, "#include <assert.h>", "/* XilianOS: return errors on bad bounds. */")
    for condition, action in (
        ("num <= 288", "return TINF_DATA_ERROR;"),
        ("lengths[i] <= 15", "return TINF_DATA_ERROR;"),
        ("num >= 0 && num <= 32", "d->overflow = 1; return;"),
        ("d->bitcount <= 32", "d->overflow = 1; return;"),
        ("num >= 0 && num <= d->bitcount", "d->overflow = 1; return 0;"),
        ("len <= 15", "d->overflow = 1; return 288;"),
        ("base + offs >= 0 && base + offs < 288", "d->overflow = 1; return 288;"),
    ):
        text = change(text, f"assert({condition});", f"if (!({condition})) {{ {action} }}")
    # The bit reader pulls only the byte needed for the next symbol. Require
    # the final block to end in the last compressed byte before the trailer.
    text = change(text, "if (d.overflow) {",
                  "/* XilianOS: reject trailing data and additional members. */\n"
                  "\tif (d.overflow || d.source != d.source_end || d.bitcount >= 8) {")
    # Stored block LEN is a 16-bit value. Compare it as a pointer difference.
    marker = "static int tinf_inflate_uncompressed_block"
    head, stored = text.split(marker)
    for name in ("source", "dest"):
        expr = f"d->{name}_end - d->{name} < "
        stored = change(stored, expr + "length)", expr + "(int) length)")
    text = head + marker + stored
    return text.encode("ascii")


def prepare(build=BUILD, archive=None):
    if build.resolve() != build:
        raise ValueError("build directory must not be redirected")
    build.mkdir(exist_ok=True)
    path = archive or build / CACHE
    if archive is not None or path.exists():
        with path.open("rb") as f:
            raw = f.read(SIZE + 1)
    else:
        with urlopen(URL, timeout=30) as f:
            raw = f.read(SIZE + 1)
    if len(raw) != SIZE or sha256(raw).hexdigest() != DIGEST:
        raise ValueError(f"SHA-256 mismatch for {CACHE}: expected {DIGEST}")
    if archive is None and not path.exists():
        with path.open("xb") as stream:
            stream.write(raw)
    out = Path(tempfile.mkdtemp(prefix="obj_tinf_", dir=build))
    with tarfile.open(fileobj=BytesIO(raw), mode="r:gz") as tar:
        for name in FILES:
            entry = tar.getmember(f"tinf-{REV}/{name}")
            if not entry.isfile():
                raise ValueError(f"expected regular file {name}")
            with tar.extractfile(entry) as member:
                data = member.read()
            if name == "src/tinflate.c":
                data = freestanding(data)
            if name == "src/tinfgzip.c":
                # Header cursor never precedes the start of this bounded input.
                data = b"/* XilianOS: explicit unsigned lengths for i386. */\n" + data.replace(
                    b"start - src >", b"(unsigned int)(start - src) >")
            (out / Path(name).name).write_bytes(data)
    return out


if __name__ == "__main__":
    print(prepare())
