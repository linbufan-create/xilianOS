# SPDX-License-Identifier: GPL-3.0-only
"""Validate two XOS1 images for the upper-only SRAM installer and probe."""
from hashlib import sha256
from pathlib import Path
import struct
import sys
import zlib

HALF = 0x20000
out = Path(__file__).resolve().parents[1] / "build"


def checked(path):
    if not 16 < path.stat().st_size <= HALF:
        raise SystemExit(f"Invalid half-slot size: {path}")
    image = path.read_bytes()
    magic, addr, size, crc = struct.unpack_from("<4sIII", image)
    if (magic != b"XOS1" or addr != 0x2000 or size + 16 != len(image)
            or crc != zlib.crc32(image[16:])):
        raise SystemExit(f"Bad XOS1 header or CRC: {path}")
    return image


a = checked(Path(sys.argv[1]))
b = checked(out / "XOSBOOT.BIN")
with (out / "recovery.inc").open("w", encoding="ascii") as f:
    for start in range(0, len(a), 32):
        f.write(",".join(map(str, a[start:start+32])) + ",\n")
print(f"Recovery A {len(a)} bytes {sha256(a).hexdigest()}")
print(f"Desktop B {len(b)} bytes {sha256(b).hexdigest()}")
print("Expected pair SHA256", sha256(a.ljust(HALF, b"\xff") + b.ljust(HALF, b"\xff")).hexdigest())
