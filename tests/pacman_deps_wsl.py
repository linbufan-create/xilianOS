# SPDX-License-Identifier: GPL-3.0-only
"""Versioned local dependencies, cross-invocation removal guards and record errors."""
from io import BytesIO
import os
from pathlib import Path
import subprocess
import tarfile
from tempfile import TemporaryDirectory
import unittest

from pacman_dbops_wsl import IMAGE, tree


class Dependencies(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory(dir="/tmp")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.binary = self.root / "pacman"
        self.binary.write_bytes(IMAGE.read_bytes())
        self.binary.chmod(0o700)
        self.conf = self.root / "conf"
        self.conf.write_text("[options]\n")
        self.local = self.root / "db/local"
        self.local.mkdir(parents=True)
        (self.root / "bin").mkdir()

    def package(self, name, *deps, version="1.0-1"):
        info = f"pkgname = {name}\npkgver = {version}\narch = i386\n"
        info += "".join(f"depend = {spec}\n" for spec in deps)
        dest = self.root / f"{name}.pkg.tar.gz"
        with tarfile.open(dest, "w:gz", format=tarfile.USTAR_FORMAT) as tar:
            for filename, content in ((".PKGINFO", info), ("bin/" + name, name)):
                item = tarfile.TarInfo(filename)
                item.size, item.mode = len(content), 0o644
                tar.addfile(item, BytesIO(content.encode("ascii")))
        return dest

    def transact(self, target, reject=None):
        op = "-U" if isinstance(target, Path) else "-R"
        args = [self.binary, op, "--noconfirm", "-r", self.root, "--config", self.conf, target]
        before = tree(self.root) if reject else None
        p = subprocess.run(args, stdin=subprocess.DEVNULL, cwd=self.root, timeout=5,
                           capture_output=True, text=True, umask=0o022)
        self.assertFalse((self.root / "db/db.lck").exists())
        if reject:
            self.assertEqual(p.returncode, 1, p)
            self.assertIn(reject, p.stderr, p)
            self.assertFalse(p.stdout, p)
            self.assertEqual(tree(self.root), before)
        else:
            self.assertEqual(p.returncode, 0, p)
            self.assertFalse(p.stderr, p)

    def test_sibling_names_and_chain(self):
        reader = self.package("reader", "core>=1.9", "data")
        user = self.package("user", "reader")
        self.transact(self.package("core-tools", version="2.0-1"))
        self.transact(reader, "reader requires core>=1.9")
        self.transact(self.package("core", version="1.8-7"))
        self.transact(reader, "reader requires core>=1.9")
        self.transact("core")
        self.transact(self.package("core", version="1.10-1"))
        self.transact(reader, "reader requires data")
        self.transact(self.package("data"))
        self.transact(reader)
        self.transact(user)
        self.transact("core-tools")
        self.transact("data", "reader requires data")
        self.transact("core", "reader requires core>=1.9")
        self.transact("reader", "user requires reader")
        self.transact("user")
        self.transact("reader")
        self.transact("core")
        self.transact("data")
        self.assertFalse(list(self.local.iterdir()))
        self.assertFalse(list((self.root / "bin").iterdir()))

    def test_releases_and_comparators(self):
        self.transact(self.package("lib", version="3.0-2"))
        for spec in ("lib", "lib=3.0", "lib=3.0-2", "lib<3.0-3", "lib>3.0-1",
                     "lib>=3.0-2", "lib<=3.0-2"):
            with self.subTest(spec=spec):
                self.transact(self.package("app", spec))
                self.transact("lib", f"app requires {spec}")
                self.transact("app")
        for spec in ("lib=3.0-1", "lib>3.0", "lib<3", "lib<=2.9", "lib>=3.0-3"):
            with self.subTest(spec=spec):
                self.transact(self.package("app", spec), f"app requires {spec}")
        self.transact("lib")

    def test_invalid_dependency_blocks(self):
        self.transact(self.package("lib"))
        self.transact(self.package("app", "lib"))
        record = self.local / "app-1.0-1/desc"
        original = record.read_bytes()
        block = b"%DEPENDS%\nlib\n\n"
        self.assertEqual(original.count(block), 1)
        more = self.package("more")
        for damaged in (original + block, original + b"\0", original[:-1],
                        original.replace(b"%NAME%\napp", b"%NAME%\nother"),
                        original.replace(block, block + block),
                        *(original.replace(block, b"%DEPENDS%\n" + lines + b"\n\n")
                          for lines in (b"", b"lib>", b"lib\nlib", b"app", b"lib\0", b"../file"))):
            with self.subTest(damaged=damaged):
                record.write_bytes(damaged)
                self.transact("lib", "could not open database")
                self.transact(more, "could not open database")
        record.write_bytes(original)
        other = self.root / "outside"
        record.rename(other)
        self.transact("lib", "could not open database")
        record.symlink_to(other)
        self.transact("lib", "could not open database")
        record.unlink()
        os.link(other, record)
        self.transact("lib", "could not open database")
        other.unlink()
        self.transact("lib", "app requires lib")
        self.transact("app")
        self.transact("lib")


if __name__ == "__main__":
    unittest.main()
