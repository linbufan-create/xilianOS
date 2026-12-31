# SPDX-License-Identifier: GPL-3.0-only
"""Prepare the embedded LZ4 block or an HD slot C image from a verified XOS1."""
import argparse
import ctypes as c
import ctypes.util
from pathlib import Path
import struct
import zlib

SLOT = 128 * 1024
MAX_KERNEL = 192 * 1024
HEADER = struct.Struct("<4sIII")


def check_image(image):
    if len(image) <= HEADER.size:
        raise ValueError("Short XOS1 image")
    magic, base, size, crc = HEADER.unpack_from(image)
    if (magic != b"XOS1" or base != 0x2000 or not 0 < size <= MAX_KERNEL
            or len(image) != size + HEADER.size or zlib.crc32(image[HEADER.size:]) != crc):
        raise ValueError("Invalid XOS1 image")


def compress(image):
    lib = c.CDLL(c.util.find_library("lz4") or "liblz4.so.1")
    lib.LZ4_compress_HC.argtypes = [c.c_char_p, c.c_char_p, c.c_int, c.c_int, c.c_int]
    lib.LZ4_decompress_safe.argtypes = [c.c_char_p, c.c_char_p, c.c_int, c.c_int]
    packed = c.create_string_buffer(lib.LZ4_compressBound(len(image)))
    n = lib.LZ4_compress_HC(image, packed, len(image), len(packed), 12)
    if n <= 0:
        raise ValueError("LZ4 compression failed")
    test = c.create_string_buffer(len(image))
    if lib.LZ4_decompress_safe(packed, test, n, len(test)) != len(image) or test.raw != image:
        raise ValueError("LZ4 round trip failed")
    return packed.raw[:n]


def slot_c(image):
    check_image(image)
    if len(image) <= SLOT:
        return image
    block = compress(image)
    if HEADER.size + len(block) > SLOT:
        raise ValueError("Compressed kernel exceeds slot C. Use XOSHD.BIN on SD.")
    return HEADER.pack(b"XLC1", len(image), len(block), zlib.crc32(block)) + block


def include(path, data):
    with path.open("w", encoding="ascii") as dest:
        for start in range(0, len(data), 32):
            dest.write(",".join(map(str, data[start:start+32])) + ",\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--slot-c", action="store_true", help="pack the HD NOR slot only")
    args = parser.parse_args()
    out = Path(__file__).resolve().parents[1] / "build"
    if args.slot_c:
        image = (out / "XOSHD.BIN").read_bytes()
        stored = slot_c(image)
        (out / "slot_c.bin").write_bytes(stored)
        include(out / "slot_c.inc", stored)
        print(f"HD XOS1 {len(image)} bytes -> C {stored[:4].decode()} {len(stored)} bytes")
    else:
        image = (out / "XOSBOOT.BIN").read_bytes()
        check_image(image)
        packed = compress(image)
        include(out / "packed.inc", packed)
        print(f"XOS1 {len(image)} bytes -> LZ4 {len(packed)} bytes")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError) as error:
        raise SystemExit(str(error)) from error
