# SPDX-License-Identifier: GPL-3.0-only
"""Run the Linux i386 pacman ELF against private, previously installed packages."""
import os
from pathlib import Path
import stat
import subprocess
from tempfile import TemporaryDirectory
import unittest

from pacman_archive import PAYLOAD_LIMIT, member, package
from pacman_dbops_wsl import IMAGE, fingerprint, tree
from pacman_wsl import package as local_record


OLD = [("bin/tool", b"old tool", 0o755), ("bin/obsolete", b"remove me", 0o644),
       ("bin/static", b"unchanged", 0o644)]
NEW = [("bin/tool", b"replacement\0" * 400, 0o644), ("bin/static", b"unchanged", 0o644),
       ("bin/added", b"brand new", 0o755)]


class Upgrades(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory(dir="/tmp")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.binary = self.root / "pacman"
        self.binary.write_bytes(IMAGE.read_bytes())
        self.binary.chmod(0o700)
        self.bin = self.root / "bin"
        self.bin.mkdir()
        self.local = self.root / "db/local"
        self.local.mkdir(parents=True)
        conf = self.root / "conf"
        conf.write_text("[options]\n")
        self.paths = ["-r", self.root, "--config", conf]

    def bundle(self, name, version, files=None, deps=(), gzip=False):
        if files is None:
            files = [(f"bin/{name}", version.encode(), 0o755)]
        info = f"pkgname = {name}\npkgver = {version}\narch = i386\n"
        info += "".join(f"depend = {spec}\n" for spec in deps)
        raw = package((".PKGINFO", info.encode(), 0o644), *files)
        path = self.root / (f"{name}-{version}.pkg.tar" + (".gz" if gzip else ""))
        path.write_bytes(member(raw) if gzip else raw)
        return path

    def invoke(self, op, *targets):
        flags = ["--noconfirm"] if op in ("-U", "-R") else []
        return subprocess.run([self.binary, op, *flags, *self.paths, *targets],
                              cwd=self.root, timeout=5, stdin=subprocess.DEVNULL,
                              capture_output=True, text=True, umask=0o022)

    def success(self, output, op, *targets):
        p = self.invoke(op, *targets)
        self.assertEqual((p.returncode, p.stdout, p.stderr), (0, output, ""), p)
        self.assertFalse((self.root / "db/db.lck").exists())

    def reject(self, target, reason=None):
        # Every failure exercised here should be caught before deleting any file.
        # Compare inode, mtime, content, permissions and links, including the DB.
        before = tree(self.root)
        p = self.invoke("-U" if isinstance(target, Path) else "-R", target)
        self.assertEqual((p.returncode, p.stdout), (1, ""), p)
        self.assertTrue(p.stderr, p)
        if reason:
            self.assertIn(reason, p.stderr)
        self.assertEqual(tree(self.root), before, p)

    def install(self, name, version, files=None, deps=()):
        self.success(f"installed {name} {version}\n", "-U", self.bundle(name, version, files, deps))

    def test_changed_retained_added_and_dropped(self):
        self.install("kit", "1.9-2", OLD)
        self.success("upgraded kit 1.10-1\n", "-U", self.bundle("kit", "1.10-1", NEW, gzip=True))
        self.success("kit 1.10-1\n", "-Q")
        self.success("", "-T", "kit=1.10-1")
        self.success("", "-Qqk", "kit")
        record = self.local / "kit-1.10-1"
        self.assertEqual(list(self.local.iterdir()), [record])
        self.assertEqual(set(self.bin.iterdir()), {self.root / path for path, _, _ in NEW})
        listing = ""
        desc = "%NAME%\nkit\n\n%VERSION%\n1.10-1\n\n%XOSFILES%\n"
        for name, data, mode in sorted(NEW):
            path = self.root / name
            self.assertEqual(path.read_bytes(), data)
            self.assertEqual(stat.S_IMODE(path.stat().st_mode), mode)
            listing += name + "\n"
            desc += f"{len(data)} {mode} {fingerprint(data)} {name}\n"
        self.assertEqual((record / "files").read_bytes(), ("%FILES%\n" + listing + "\n").encode())
        self.assertEqual((record / "desc").read_bytes(), (desc + "\n").encode())
        self.success("upgraded kit 2-1\n", "-U", self.bundle("kit", "2-1"))
        self.assertEqual(list(self.bin.iterdir()), [self.bin / "kit"])
        self.success(f"{self.bin}/kit\n", "-Qql", "kit")
        self.success("removed kit 2-1\n", "-R", "kit")
        self.assertFalse(list(self.local.iterdir()) or list(self.bin.iterdir()))

    def test_strict_version_ordering(self):
        self.install("kit", "1.9-9")
        for version in ("1.9-9", "01.09-009", "1.9-8", "1.8-42", "1.9rc-10"):
            with self.subTest(version=version):
                self.reject(self.bundle("kit", version, NEW))
        for version in ("1.9-10", "1.10rc-1", "1.10-1"):
            self.success(f"upgraded kit {version}\n", "-U", self.bundle("kit", version))
            self.success(f"kit {version}\n", "-Q")
            self.assertEqual((self.bin / "kit").read_bytes(), version.encode())

    def test_large_single_file_boundary(self):
        payload = bytes(range(256)) * (PAYLOAD_LIMIT // 256)
        def files(data):
            return [("bin/kit", data, 0o755)]

        self.install("kit", "1-1", files(payload[:65537]))
        self.reject(self.bundle("kit", "1-2", files(payload + b"x"), gzip=True))
        self.success("upgraded kit 1-2\n", "-U", self.bundle("kit", "1-2", files(payload), gzip=True))
        self.assertEqual((self.bin / "kit").read_bytes(), payload)
        self.success("", "-Qqkk", "kit")
        self.reject(self.bundle("kit", "1-3", files(payload + b"x")))
        self.success("removed kit 1-2\n", "-R", "kit")
        self.assertFalse(list(self.local.iterdir()) or list(self.bin.iterdir()))

    def test_full_payload_exchange(self):
        old = [(f"bin/x{i}", bytes([i]) * 8192, 0o755) for i in range(8)]
        new = [(f"bin/x{i}", bytes([i + 1]) * 8192, 0o644) for i in reversed(range(4, 12))]
        self.install("kit", "1-1", old)
        self.success("upgraded kit 1-2\n", "-U", self.bundle("kit", "1-2", new, gzip=True))
        self.assertEqual(set(self.bin.iterdir()), {self.root / path for path, _, _ in new})
        for name, data, mode in new:
            self.assertEqual((self.root / name).read_bytes(), data)
            self.assertEqual(stat.S_IMODE((self.root / name).stat().st_mode), mode)
        self.success("removed kit 1-2\n", "-R", "kit")

    def test_changed_old_member(self):
        self.install("kit", "1-1", OLD)
        new = self.bundle("kit", "2-1", NEW)
        for name, data, mode in OLD:
            with self.subTest(name=name):
                path = self.root / name
                path.write_bytes(b"!" + data[1:])
                self.reject(new)
                path.write_bytes(data)
                path.chmod(0o600)
                self.reject(new)
                path.chmod(mode)
                path.unlink()
                self.reject(new)
                path.write_bytes(data)
                path.chmod(mode)
        self.success("upgraded kit 2-1\n", "-U", new)

    def test_changed_old_metadata(self):
        self.install("kit", "1-1", OLD)
        new = self.bundle("kit", "2-1", NEW)
        record = self.local / "kit-1-1"
        # Keep size, mode and fingerprint identical to the original. The
        # path binding itself must stop the removal of an unrelated file.
        other = self.bin / "other"
        other.write_bytes((self.bin / "obsolete").read_bytes())
        other.chmod(0o644)
        for key in ("desc", "files"):
            path = record / key
            original = path.read_bytes()
            path.write_bytes(original.replace(b"bin/obsolete", b"bin/other"))
            self.reject(new)
            path.write_bytes(original)
        (record / "extra").write_bytes(b"preserve me")
        self.reject(new)
        (record / "extra").unlink()
        self.success("upgraded kit 2-1\n", "-U", new)
        self.assertEqual(other.read_bytes(), b"remove me")

    def test_colliding_new_member(self):
        self.install("kit", "1-1", OLD)
        new = self.bundle("kit", "2-1", NEW)
        added = self.bin / "added"
        added.write_bytes(b"mine")
        self.reject(new)
        added.unlink()
        added.symlink_to(self.bin / "tool")
        self.reject(new)
        added.unlink()
        added.mkdir()
        self.reject(new)
        added.rmdir()
        self.success("upgraded kit 2-1\n", "-U", new)

    def test_links_and_existing_lock(self):
        self.install("kit", "1-1", OLD)
        new = self.bundle("kit", "2-1", NEW)
        path = self.bin / "tool"
        alias = self.root / "copy"
        os.link(path, alias)
        self.reject(new)
        alias.unlink()
        path.rename(alias)
        path.symlink_to(alias)
        self.reject(new)
        path.unlink()
        alias.rename(path)
        lock = self.root / "db/db.lck"
        lock.write_bytes(b"busy")
        self.reject(new)
        lock.unlink()
        self.success("upgraded kit 2-1\n", "-U", new)

    def test_shared_ownership(self):
        self.install("kit", "1-1", OLD)
        new = self.bundle("kit", "2-1", NEW)
        owner = local_record(self.local, "owner", "1-1", [])
        for name in ("tool", "static", "obsolete", "added"):
            with self.subTest(name=name):
                # Even a missing file still has an owner in this database.
                (owner / "files").write_text(f"%FILES%\nbin/{name}\n\n")
                self.reject(new)
        (owner / "files").write_text("%FILES%\nbin/tool-extra\n\n")
        self.success("upgraded kit 2-1\n", "-U", new)

    def test_replacing_direct_dependencies(self):
        self.install("engine", "1-1")
        self.install("kit", "1-1", deps=["engine"])
        new = self.bundle("kit", "2-1", deps=["runtime>=1.10"])
        self.reject(new, "kit requires runtime>=1.10")
        self.install("runtime", "1.9-1")
        self.reject(new, "kit requires runtime>=1.10")
        self.reject("engine", "kit requires engine")
        self.success("upgraded runtime 1.10-1\n", "-U", self.bundle("runtime", "1.10-1"))
        self.success("upgraded kit 2-1\n", "-U", new)
        desc = (self.local / "kit-2-1/desc").read_text()
        self.assertIn("%DEPENDS%\nruntime>=1.10\n\n", desc)
        self.assertNotIn("engine", desc)
        self.success("removed engine 1-1\n", "-R", "engine")
        self.reject("runtime", "kit requires runtime>=1.10")

    def test_restore_mode_before_removal(self):
        self.install("kit", "1-1", OLD)
        update = self.bundle("kit", "2-1", NEW)
        before = tree(self.root)
        for op, target in [("-U", update), ("-R", "kit")]:
            p = subprocess.run([self.binary, op, "--noconfirm", *self.paths, target],
                               cwd=self.root, timeout=5, stdin=subprocess.DEVNULL,
                               capture_output=True, text=True, umask=0o077)
            self.assertEqual(p.returncode, 1, p)
            self.assertIn("cannot preserve package file modes", p.stderr)
            self.assertEqual(tree(self.root), before, p)
        (self.bin / ".pm-mode").write_bytes(b"existing")
        self.reject(update)
        self.reject("kit")

    def test_no_unremovable_cycle(self):
        self.install("base", "1-1")
        self.install("left", "1-1", deps=["base>=1"])
        self.install("right", "1-1", deps=["base"])
        self.install("shell", "1-1", deps=["left", "right"])
        for edge in ["left", "shell>=1"]:
            self.reject(self.bundle("base", "2-1", deps=[edge]), "dependency cycle through base")
        # A diamond with a shared provider has no back edge.
        newer = self.bundle("shell", "2-1", deps=["right", "left", "base=1"])
        self.success("upgraded shell 2-1\n", "-U", newer)
        for name in ["shell", "right", "left", "base"]:
            version = "2-1" if name == "shell" else "1-1"
            self.success(f"removed {name} {version}\n", "-R", name)

    def test_reverse_dependencies(self):
        self.install("kit", "1.0-1")
        self.install("flex", "1-1", deps=["kit>=1.0"])
        self.install("pinned", "1-1", deps=["kit=1.0"])
        self.install("limited", "1-1", deps=["kit<1.0-3"])
        self.success("upgraded kit 1.0-2\n", "-U", self.bundle("kit", "1.0-2"))
        self.reject(self.bundle("kit", "1.0-3"), "limited requires kit<1.0-3")
        self.success("removed limited 1-1\n", "-R", "limited")
        newer = self.bundle("kit", "1.1-1")
        self.reject(newer, "pinned requires kit=1.0")
        self.success("removed pinned 1-1\n", "-R", "pinned")
        self.success("upgraded kit 1.1-1\n", "-U", newer)
        self.reject("kit", "flex requires kit>=1.0")


if __name__ == "__main__":
    unittest.main()
