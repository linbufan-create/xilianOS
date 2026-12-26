# SPDX-License-Identifier: GPL-3.0-only
"""Pack the flat kernel, including the SDK startup at 0x2000."""
from pathlib import Path
import struct
import zlib
import sys
import re

out = Path(__file__).resolve().parents[1] / "build"
payload = (out / "XilianOS.bin").read_bytes()
link_map = Path(sys.argv[1]).read_text()
match = re.search(r"^\s*([0-9a-fA-F]+)\s+.*__bss_end = ", link_map, re.M)
if not match or int(match[1], 16) > 0x40000 or not 0 < len(payload) <= 0x30000:
    raise SystemExit("Kernel exceeds the SD boot memory contract")
image = struct.pack("<4sIII", b"XOS1", 0x2000, len(payload), zlib.crc32(payload)) + payload
(out / "XOSBOOT.BIN").write_bytes(image)
with (out / "kernel.inc").open("w", encoding="ascii") as f:
    for start in range(0, len(image), 32):
        f.write(",".join(map(str, image[start:start + 32])) + ",\n")
