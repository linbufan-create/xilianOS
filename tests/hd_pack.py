# SPDX-License-Identifier: GPL-3.0-only
"""Exercise the production HD packer with the same liblz4 as the build."""
from pathlib import Path
import random
import struct
import sys
import zlib

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from flash_pack import slot_c


def xos(payload):
    return struct.pack("<4sIII", b"XOS1", 0x2000, len(payload), zlib.crc32(payload)) + payload


def reject(image, reason):
    try:
        slot_c(image)
    except ValueError as error:
        assert reason in str(error), str(error)
    else:
        raise AssertionError(f"Accepted {reason}")


def main():
    if not __debug__:
        raise SystemExit("HD pack tests require assertions. Remove -O/-OO and unset PYTHONOPTIMIZE.")
    for n in (1, 131055, 131056):
        raw = xos(b"B" * n)
        assert slot_c(raw) == raw
    for n in (131057, 131072, 131073, 196608):
        raw = xos(b"C" * n)
        packed = slot_c(raw)
        assert 16 < len(packed) <= 131072
        assert struct.unpack_from("<4sIII", packed) == (
            b"XLC1", len(raw), len(packed) - 16, zlib.crc32(packed[16:]))
    reject(xos(b""), "Short XOS1")
    reject(xos(bytes(196609)), "Invalid XOS1")
    for offset in (0, 4, 8, 12, 16, len(raw) - 1):
        bad = bytearray(raw)
        bad[offset] ^= 1
        reject(bytes(bad), "Invalid XOS1")
    # High-entropy data should fail the physical slot check after compression.
    reject(xos(random.Random(42).randbytes(196608)), "exceeds slot C")
    print("HD PACK PASS: raw boundary, XLC1, CRC, oversize and incompressible input")


if __name__ == "__main__":
    main()
