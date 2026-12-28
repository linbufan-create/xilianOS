# SPDX-License-Identifier: GPL-3.0-only
"""Make a BIOS GRUB CD from the PC kernel. Run under Linux or WSL."""
from hashlib import sha256
from pathlib import Path
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT / "build/pc"


def main():
    source = BUILD / "XilianOS.elf"
    config = ROOT / "boot/pc/grub.cfg"
    target = BUILD / "XilianOS.iso"
    # Only stage the PC kernel and GRUB config. Keep the previous ISO on errors.
    with tempfile.TemporaryDirectory(prefix="cd_", dir=BUILD) as work:
        iso = Path(work) / "XilianOS.iso"
        tree = Path(work) / "tree"
        boot = tree / "boot"
        (boot / "grub").mkdir(parents=True)
        shutil.copyfile(source, boot / source.name)
        cfg = boot / "grub/grub.cfg"
        cfg.write_bytes(config.read_bytes().replace(b"\r\n", b"\n"))
        subprocess.run(["grub-file", "--is-x86-multiboot", boot / source.name], check=True)
        subprocess.run(["grub-script-check", cfg], check=True)
        subprocess.run(["grub-mkrescue", "-d", "/usr/lib/grub/i386-pc", "-o", iso, tree],
                       check=True)
        iso.replace(target)
    for item in source, target:
        print(item, "SHA256", sha256(item.read_bytes()).hexdigest())


if __name__ == "__main__":
    main()
