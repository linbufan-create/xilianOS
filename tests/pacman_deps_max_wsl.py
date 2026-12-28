# SPDX-License-Identifier: GPL-3.0-only
"""WSL i386 pacman transactions with all dependency, path and payload slots full."""
from io import BytesIO
import os
from pathlib import Path
import subprocess
import tarfile
from tempfile import TemporaryDirectory
import unittest


IMAGE = Path(__file__).resolve().parents[1] / "build/pacman.elf"
VERSION = "1" * 21 + "-1"
TARGET = "t" * 23
PROVIDERS = [f"p{i:022d}" for i in reversed(range(8))]
SPECS = [name + ">=" + VERSION for name in PROVIDERS]


class MaximumDependencies(unittest.TestCase):
    def package(self, name, deps=(), count=1):
        dest = self.root / f"{name}.pkg.tar.gz"
        info = (f"pkgname = {name}\npkgver = {VERSION}\narch = i386\nsize = {count * 8192}\n"
                + "".join(f"depend = {dep}\n" for dep in deps))
        members = [(".PKGINFO", info.encode(), 0o644)]
        # Reverse archive order, with a full 31-byte relative path for every entry.
        members += [(f"bin/{name}-00{i}", bytes([i]) * 8192, 0o755)
                    for i in reversed(range(count))]
        with tarfile.open(dest, "w:gz", format=tarfile.USTAR_FORMAT) as archive:
            for path, data, mode in members:
                item = tarfile.TarInfo(path)
                item.mode, item.size = mode, len(data)
                archive.addfile(item, BytesIO(data))
        return dest

    def pm(self, cmd, arg, success=True):
        opts = ["--noconfirm"] if cmd in ("-U", "-R") else []
        p = subprocess.run([self.binary, cmd, *opts, "-b", self.db, "-r", self.root,
                            "--config", self.conf, arg], cwd=self.root, umask=0o022,
                           stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=5)
        self.assertEqual(p.returncode, 0 if success else 1, p)
        self.assertFalse((self.db / "db.lck").exists())
        if success:
            self.assertEqual(p.stderr, "", p)
        return p

    def setUp(self):
        tmp = TemporaryDirectory(dir="/tmp")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.binary = self.root / "pacman"
        self.binary.write_bytes(IMAGE.read_bytes())
        self.binary.chmod(0o700)
        self.db = self.root / "db"
        self.local = self.db / "local"
        self.local.mkdir(parents=True)
        self.bin = self.root / "bin"
        self.bin.mkdir()
        self.conf = self.root / "conf"
        self.conf.write_text("[options]\n")
        self.record = self.local / f"{TARGET}-{VERSION}"
        for name in PROVIDERS:
            self.pm("-U", self.package(name))
        self.pm("-U", self.package(TARGET, SPECS, 8))

    def test_full_manifest_and_reverse_dependencies(self):
        desc = (self.record / "desc").read_bytes()
        prefix = (f"%NAME%\n{TARGET}\n\n%VERSION%\n{VERSION}\n\n%DEPENDS%\n"
                  + "\n".join(SPECS) + "\n\n%XOSFILES%\n")
        self.assertTrue(desc.startswith(prefix.encode()))
        self.assertEqual(self.pm("-Qk", TARGET).stdout,
                         f"{TARGET}: 8 total files, 0 missing files\n")
        for i, provider in enumerate(PROVIDERS):
            self.assertEqual((self.bin / f"{TARGET}-00{i}").read_bytes(), bytes([i]) * 8192)
            p = self.pm("-R", provider, success=False)
            self.assertIn(f"{TARGET} requires {SPECS[i]}", p.stderr)
        self.pm("-R", TARGET)
        for provider in PROVIDERS:
            self.pm("-R", provider)
        self.assertFalse(list(self.local.iterdir()))
        self.assertFalse(list(self.bin.iterdir()))

    @unittest.skipIf(os.geteuid() == 0, "requires unprivileged directory permissions")
    def test_restore_full_records_on_rmdir_failure(self):
        before = {path: path.read_bytes() for path in self.record.iterdir()}
        old = self.local.stat().st_mode & 0o777
        # Metadata unlinks succeed, rmdir fails in the non-writable parent.
        self.local.chmod(0o555)
        try:
            p = self.pm("-R", TARGET, success=False)
            self.assertNotIn("transaction aborted", p.stderr)
            self.assertEqual({path: path.read_bytes() for path in self.record.iterdir()}, before)
        finally:
            self.local.chmod(old)
        self.assertIn(SPECS[-1], self.pm("-R", PROVIDERS[-1], success=False).stderr)
        self.pm("-R", TARGET)


if __name__ == "__main__":
    unittest.main()
