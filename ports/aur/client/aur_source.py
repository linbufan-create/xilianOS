# SPDX-License-Identifier: GPL-3.0-only
"""Package trusted source bytes for the small RAMFS AUR client."""
from gzip import GzipFile
from io import BytesIO
import re
import tarfile


def guest_dependencies(fields):
    # client.c consumes one EDGES slot per line, even for repeated constraints.
    deps = [d for d in fields.get("depends", []) if d not in ("glibc", "gcc-libs")]
    if len(deps) > 12:
        raise ValueError("too many xaur dependencies")
    return deps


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
        # close() appends two end blocks, then pads to a 10 KiB record.
        required = raw.tell() + 2 * tarfile.BLOCKSIZE
    if required > 256 * 1024:
        raise ValueError("source tar exceeds 256 KiB")
    # Preserve existing mirror hashes whenever the full record fits.
    if raw.tell() > 256 * 1024:
        raw.truncate(required)
    compressed = BytesIO()
    with GzipFile(mode="wb", fileobj=compressed, mtime=0) as stream:
        stream.write(raw.getvalue())
    if compressed.tell() > 96 * 1024:
        raise ValueError("compressed sources exceed 96 KiB")
    return compressed.getvalue()


def project_archive(base, files, target=None):
    """Store a bounded declarative build plan. Do not transfer shell recipes as commands."""
    import aur_targets
    if ".xaur-plan" in files:
        raise ValueError("reserved project metadata name")
    if target is None:
        try:
            target = aur_targets.select(files, base)
        except ValueError:
            # A library can be header-only or declare an explicit library target.
            target = aur_targets.select(files, base, True)
    files = dict(files)
    # The guest creates directories only for retained files and checks
    # each -I path with stat. Match the archive, not the host filesystem.
    includes = list(dict.fromkeys(d for d in target.includes if d != "."))
    for directory in includes:
        if not any(name.startswith(directory + "/") for name in files):
            raise ValueError(f"{base}: missing include directory in source archive: {directory}")
    for directory in ("include", "src"):
        if any(name.startswith(directory + "/") for name in files) and directory not in includes:
            includes.append(directory)
    defines = list(target.defines)
    if target.config is not None:
        if "config.h" in files:
            raise ValueError("refusing to replace source config.h")
        files["config.h"] = target.config.encode("ascii")
        defines.append("HAVE_CONFIG_H=1")
    # Retain the original simple BASE.c snapshot format.
    if (target.units != [base + ".c"] or includes or defines or target.links):
        lines = ["XAU1"]
        for key, values in (("I", includes), ("D", defines), ("L", target.links), ("C", target.units)):
            for value in values:
                if len(value) > 80 or not re.fullmatch(r"[a-zA-Z0-9+_./=-]+", value):
                    raise ValueError("unsupported guest plan field")
                # sync.c and xtcc.c allow 63 name bytes plus a terminator.
                if key == "D" and len(value.partition("=")[0]) > 63:
                    raise ValueError(f"{base}: macro name exceeds the guest limit of 63 bytes")
                lines.append(key + " " + value)
        plan = ("\n".join(lines) + "\n").encode("ascii")
        if len(plan) > 2048:
            raise ValueError("guest plan too large")
        files[".xaur-plan"] = plan
    return source_archive(files)
