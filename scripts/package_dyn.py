# SPDX-License-Identifier: GPL-3.0-only
"""Build the explicit Linux interpreter and package a real dynamic PIE and DSO."""
import subprocess
import tempfile
from pathlib import Path

import pacman_demo as pm


def main():
    subprocess.run(["pwsh", "-NoProfile", "-File", pm.ROOT / "scripts/build_dyn.ps1"], check=True)
    with tempfile.TemporaryDirectory(dir=pm.BUILD) as tmp:
        work = Path(tmp)
        loader = work / "ld-xos"
        pm.guest(pm.ROOT / "apps/tools/ld_xos.c", loader)
        pm.publish(loader)
        files = {"bin/" + p: (pm.BUILD / p).read_bytes() for p in ("dyn", "ld-xos", "libsum.so")}
        pm.build_package(work, "xosdyn", "pm_xosdyn", "i386 dynamic linking demo", files)


if __name__ == "__main__":
    main()
