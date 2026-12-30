# SPDX-License-Identifier: GPL-3.0-only
"""Package trusted source bytes for the small RAMFS AUR client."""
from gzip import GzipFile
from io import BytesIO
import re
import tarfile


def source_archive(files: dict[str, bytes]) -> bytes:
    """Produce a deterministic single-member gzip of prefix-free ustar records."""
    if not 1 <= len(files) <= 24 or sum(map(len, files.values())) > 256 * 1024:
        raise ValueError("expected 1-24 files within 256 KiB")
    raw = BytesIO()
    with tarfile.open(mode="w", fileobj=raw, format=tarfile.USTAR_FORMAT) as archive:
        for name, contents in sorted(files.items()):
            parts = name.split("/")
            if (len(name) > 80 or any(p in (".", "..") or not re.fullmatch(
                    r"[a-zA-Z0-9+_.-]{1,63}", p) for p in parts)
                    or any("/".join(parts[:n]) in files for n in range(1, len(parts)))):
                raise ValueError(f"invalid archive path: {name!r}")
            entry = tarfile.TarInfo(name)
            entry.size = len(contents)
            archive.addfile(entry, BytesIO(contents))
    if raw.tell() > 256 * 1024:
        raise ValueError("source tar exceeds 256 KiB")
    compressed = BytesIO()
    with GzipFile(mode="wb", fileobj=compressed, mtime=0) as stream:
        stream.write(raw.getvalue())
    if compressed.tell() > 96 * 1024:
        raise ValueError("compressed sources exceed 96 KiB")
    return compressed.getvalue()
