# SPDX-License-Identifier: GPL-3.0-only
"""Encode the verified XOS1 payload as one raw LZ4 block using liblz4."""
import ctypes as c
import ctypes.util
from pathlib import Path
import struct
import zlib

out = Path(__file__).resolve().parents[1] / "build"
image = (out / "XOSBOOT.BIN").read_bytes()
magic, base, size, crc = struct.unpack_from("<4sIII", image)
if (magic != b"XOS1" or base != 0x2000 or not 0 < size <= 0x30000
        or len(image) != size + 16 or zlib.crc32(image[16:]) != crc):
    raise SystemExit("Invalid XOS1 image")
lib = c.CDLL(c.util.find_library("lz4") or "liblz4.so.1")
lib.LZ4_compress_HC.argtypes = [c.c_char_p, c.c_char_p, c.c_int, c.c_int, c.c_int]
lib.LZ4_decompress_safe.argtypes = [c.c_char_p, c.c_char_p, c.c_int, c.c_int]
packed = c.create_string_buffer(lib.LZ4_compressBound(len(image)))
n = lib.LZ4_compress_HC(image, packed, len(image), len(packed), 12)
if n <= 0:
    raise SystemExit("LZ4 compression failed")
test = c.create_string_buffer(len(image))
if lib.LZ4_decompress_safe(packed, test, n, len(test)) != len(image) or test.raw != image:
    raise SystemExit("LZ4 round trip failed")
with (out / "packed.inc").open("w", encoding="ascii") as dest:
    for start in range(0, n, 32):
        dest.write(",".join(map(str, packed.raw[start:min(n, start+32)])) + ",\n")
print(f"XOS1 {len(image)} bytes -> LZ4 {n} bytes")
