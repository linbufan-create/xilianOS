# SPDX-License-Identifier: GPL-3.0-only
"""Exercise offline -Sl and -S with the production i386 ELF in a private WSL tree."""
import ctypes
import os
from pathlib import Path
import resource
import signal
import stat
import struct
import subprocess
from tempfile import TemporaryDirectory
import unittest

from pacman_archive import member, package
from pacman_dbops_wsl import IMAGE, tree
from pacman_wsl import package as local_record


IN_MODIFY, IN_CREATE, IN_DELETE = 2, 0x100, 0x200


class OfflineSync(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory(dir="/tmp")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.binary = self.root / "pacman"
        self.binary.write_bytes(IMAGE.read_bytes())
        self.binary.chmod(0o700)
        self.bin = self.root / "bin"
        self.local = self.root / "db/local"
        self.lock = self.root / "db/db.lck"
        self.repo = self.root / "repo"
        for folder in self.bin, self.local, self.repo:
            folder.mkdir(parents=True)
        self.conf = self.root / "pm.conf"
        self.conf.write_text("[options]\n")

    def bundle(self, name, *deps, version="1-1", files=None, gzip=False, stem=None):
        info = f"pkgname = {name}\npkgver = {version}\narch = i386\n"
        info += "".join(f"depend = {spec}\n" for spec in deps)
        if files is None:
            files = [("bin/" + name, (name + " " + version).encode(), 0o755)]
        raw = package((".PKGINFO", info.encode(), 0o644), *files)
        path = self.repo / ((stem or name) + (".pkg.tar.gz" if gzip else ".pkg.tar"))
        path.write_bytes(member(raw) if gzip else raw)
        return path

    def call(self, op, *args, output="", reject=False, error=None, limit=None):
        def truncate():
            signal.signal(signal.SIGXFSZ, signal.SIG_IGN)
            resource.setrlimit(resource.RLIMIT_FSIZE, (limit, limit))

        readonly = reject or error or op in ("-Sl", "-Slq") or "--list" in args
        before = tree(self.root) if readonly else None
        p = subprocess.run([self.binary, op, "-r", self.root, "--config", self.conf, *args],
                           cwd=self.root, timeout=5, stdin=subprocess.DEVNULL, umask=0o022,
                           capture_output=True, text=True, preexec_fn=truncate if limit else None)
        if before is not None:
            self.assertEqual(tree(self.root), before, p)
        if reject or error:
            self.assertEqual((p.returncode, p.stdout), (1, ""), p)
            self.assertTrue(p.stderr, p)
            if error:
                self.assertEqual(p.stderr, f"error: {error}\n", p)
        else:
            self.assertEqual((p.returncode, p.stdout, p.stderr), (0, output, ""), p)
            if not readonly:
                self.assertFalse(self.lock.exists(), p)

    def sync(self, name, output="", **kwargs):
        self.call("-S", "--noconfirm", name, output=output, **kwargs)

    def test_listing_and_installed_versions(self):
        # Sort by metadata, irrespective of archive name or directory order.
        self.bundle("zulu", gzip=True, stem="a")
        self.bundle("beta", version="4-2")
        self.bundle("alpha", stem="z")
        (self.repo / "notes.pkg.tar.gz.bak").write_text("ordinary file")
        self.call("--sync", "--list", "--quiet", output="alpha\nbeta\nzulu\n")
        self.call("-Sl", output="offline alpha 1-1\noffline beta 4-2\noffline zulu 1-1\n")
        self.call("--sync", "--noconfirm", "zulu", output="installed zulu 1-1\n")
        local_record(self.local, "beta", "2-1", ["bin/beta"])
        self.call("-Sl", output="offline alpha 1-1\noffline beta 4-2 [installed: 2-1]\n"
                  "offline zulu 1-1 [installed]\n")
        self.call("-Slq", output="alpha\nbeta\nzulu\n")
        for name in "zulu", "beta", "missing":
            with self.subTest(name=name):
                self.sync(name, reject=True)
        for name in "../alpha", "alpha>=1", "x" * 24:
            self.sync(name, error=f"invalid package name: {name}")
        self.call("-S", "alpha", error="invalid option: specify --noconfirm and at least one package name")
        self.call("-S", "--noconfirm", "alpha", "zulu",
                  error="already installed: zulu (use --needed to skip equal versions)")
        self.call("-Sq", "--noconfirm", "alpha",
                  error="invalid option: --quiet requires --list or --search for offline sync")
        self.call("-Sl", "alpha", error="invalid option: offline list takes no targets")

    def test_listing_propagates_output_failure(self):
        self.bundle("app")
        before = tree(self.root)
        with open("/dev/full", "wb") as full:
            p = subprocess.run([self.binary, "-Sl", "-r", self.root, "--config", self.conf],
                               cwd=self.root, timeout=5, stdin=subprocess.DEVNULL,
                               stdout=full, stderr=subprocess.PIPE)
        self.assertEqual(p.returncode, 1, p)
        self.assertEqual(tree(self.root), before)

    def test_empty_and_archive_name_bounds(self):
        (self.repo / "README").write_text("not an archive")
        self.call("-Sl")
        self.sync("app", reject=True)
        for suffix in ".pkg.tar", ".pkg.tar.gz":
            with self.subTest(suffix=suffix):
                stem = "x" * (63 - len(suffix))
                path = self.bundle("app", stem=stem, gzip=suffix.endswith(".gz"))
                self.call("-Slq", output="app\n")
                for invalid in (suffix, "y" + path.name):
                    bad = path.rename(self.repo / invalid)
                    self.call("-Sl", reject=True)
                    self.sync("app", reject=True)
                    bad.rename(path)
                path.unlink()

    def test_transitive_order_and_shared_provider(self):
        files = [("bin/tool", b"\0program", 0o755), ("bin/data", b"data", 0o644)]
        self.bundle("app", "cli", "core>=1.9", gzip=True, files=files)
        self.bundle("cli", "core=1.10", "lib")
        self.bundle("lib", "core<2")
        self.bundle("core", version="1.10-2", gzip=True)
        self.bundle("untouched")
        before = tree(self.root)
        self.sync("app", "installed core 1.10-2\ninstalled lib 1-1\n"
                  "installed cli 1-1\ninstalled app 1-1\n")
        self.call("-Q", output="app 1-1\ncli 1-1\ncore 1.10-2\nlib 1-1\n")
        self.call("-Qqk")
        self.call("-T", "app=1", "core>1.9")
        for filename, data, mode in files:
            path = self.root / filename
            self.assertEqual((path.read_bytes(), stat.S_IMODE(path.stat().st_mode)), (data, mode))
        self.call("-R", "--noconfirm", "core", reject=True)
        for name, version in [("app", "1-1"), ("cli", "1-1"), ("lib", "1-1"), ("core", "1.10-2")]:
            self.call("-R", "--noconfirm", name, output=f"removed {name} {version}\n")
        self.assertEqual(tree(self.root), before)

    def test_installed_provider_preferred_no_implicit_upgrade(self):
        old = self.bundle("lib", version="2-1")
        self.call("-U", "--noconfirm", old, output="installed lib 2-1\n")
        self.bundle("lib", version="3-1")
        self.bundle("reader", "lib>=2")
        self.bundle("writer", "lib>=3")
        prior = tree(self.local / "lib-2-1")
        self.sync("reader", "installed reader 1-1\n")
        self.assertEqual(tree(self.local / "lib-2-1"), prior)
        self.assertEqual((self.bin / "lib").read_bytes(), b"lib 2-1")
        self.sync("writer", reject=True)
        self.call("-R", "--noconfirm", "lib", reject=True)

    def test_missing_incompatible_cycle_and_lock(self):
        self.bundle("app", "lib>=1.9", "ui")
        self.bundle("ui", "core")
        self.bundle("core-tools")
        self.bundle("lib", version="1.10-2")
        self.sync("app", reject=True)
        for deps in [("app",), ("ui",), ("lib<1.9",), ("lib=1.10-1",)]:
            with self.subTest(deps=deps):
                self.bundle("core", *deps)
                self.sync("app", reject=True)
        self.bundle("core")
        self.bundle("lib", version="1.8-7")
        self.sync("app", reject=True)
        self.bundle("lib", version="1.10-2")
        self.lock.write_bytes(b"another transaction")
        self.call("-Slq", output="app\ncore\ncore-tools\nlib\nui\n")
        self.sync("app", reject=True)
        self.lock.unlink()
        self.sync("lib", "installed lib 1.10-2\n")
        self.sync("app", "installed core 1-1\ninstalled ui 1-1\ninstalled app 1-1\n")

    def test_eight_archives_and_ninth(self):
        for i in reversed(range(8)):
            deps = [f"p{i-1}"] if i else []
            self.bundle(f"p{i}", *deps, gzip=i % 2)
        self.call("-Slq", output="".join(f"p{i}\n" for i in range(8)))
        ninth = self.bundle("ninth")
        self.call("-Sl", reject=True)
        self.sync("p7", reject=True)
        ninth.unlink()
        self.sync("p7", "".join(f"installed p{i} 1-1\n" for i in range(8)))
        self.call("-Qqk")
        for i in range(8):
            self.assertEqual((self.bin / f"p{i}").read_bytes(), f"p{i} 1-1".encode())

    def test_invalid_repository(self):
        self.bundle("app")

        def reject():
            self.call("-Sl", reject=True)
            self.sync("app", reject=True)

        for version in "1-1", "2-1":
            duplicate = self.bundle("app", version=version, stem="duplicate", gzip=True)
            reject()
            duplicate.unlink()
        extra = self.bundle("lib", gzip=True)
        raw = extra.read_bytes()
        extra.write_bytes(raw[:-4])
        reject()
        extra.write_bytes(raw)
        outside = self.root / "outside"
        extra.rename(outside)
        extra.symlink_to(outside)
        reject()
        extra.unlink()
        os.link(outside, extra)
        reject()
        extra.unlink()
        self.repo.rename(self.root / "store")
        self.repo.symlink_to(self.root / "store")
        reject()

    def test_conflicting_files_and_database_ownership(self):
        self.bundle("lib")
        self.bundle("app", "lib", files=[("bin/lib", b"collision", 0o644)])
        self.sync("app", reject=True)
        self.bundle("app", "lib")
        target = self.bin / "app"
        target.write_bytes(b"unowned")
        self.sync("app", reject=True)
        target.unlink()
        target.symlink_to(self.conf)
        self.sync("app", reject=True)
        target.unlink()
        # A missing payload still has an owner in the installed database.
        owner = local_record(self.local, "owner", "1-1", ["bin/lib"])
        self.sync("app", reject=True)
        (owner / "files").write_text("%FILES%\nbin/app\n\n")
        self.sync("app", reject=True)
        (owner / "files").write_text("%FILES%\nbin/owner\n\n")
        (owner / "desc").write_text("%NAME%\nowner\n\n%VERSION%\n")
        self.sync("app", reject=True)

    def short_write_events(self, *targets):
        # Observe actual Linux file events to distinguish rollback from an
        # early refusal. Only the final payload exceeds RLIMIT_FSIZE (EFBIG).
        libc = ctypes.CDLL(None)
        fd = libc.inotify_init1(os.O_NONBLOCK | os.O_CLOEXEC)
        self.assertGreaterEqual(fd, 0)
        self.addCleanup(os.close, fd)
        flags = IN_MODIFY | IN_CREATE | IN_DELETE
        for folder in self.bin, self.local, self.lock.parent:
            watch = libc.inotify_add_watch(fd, os.fsencode(folder), flags)
            self.assertGreaterEqual(watch, 0)
        self.call("-S", "--noconfirm", *targets, reject=True, limit=4096)
        try:
            events = os.read(fd, 65536)
        except BlockingIOError:
            self.fail(f"no transaction events for {targets!r}")
        header = struct.Struct("=iIII")
        seen = []
        while events:
            _, mask, _, n = header.unpack_from(events)
            name = events[header.size:header.size + n].rstrip(b"\0")
            seen.append((mask & flags, name))
            events = events[header.size + n:]
        return seen

    def test_late_short_write_unwinds_dependency(self):
        local_record(self.local, "base", "2-1", ["bin/base"])
        (self.bin / "base").write_bytes(b"already installed")
        self.bundle("lib")
        self.bundle("cli", "lib")
        self.bundle("app", "cli", "base>=2", files=[("bin/app", b"x" * 8192, 0o755)])
        seen = self.short_write_events("app")
        self.assertLess(seen.index((IN_CREATE, b"cli-1-1")), seen.index((IN_MODIFY, b"app")), seen)
        for name in b"lib", b"lib-1-1", b"cli", b"cli-1-1", b"app":
            self.assertIn((IN_DELETE, name), seen)
        self.assertLess(seen.index((IN_DELETE, b"cli-1-1")), seen.index((IN_DELETE, b"lib-1-1")), seen)
        self.sync("app", "installed lib 1-1\ninstalled cli 1-1\ninstalled app 1-1\n")
        self.call("-Qqk")

    def test_late_short_write_unwinds_explicit_targets(self):
        self.bundle("base")
        self.sync("base", "installed base 1-1\n")
        self.bundle("shared", "base")
        self.bundle("first", "shared")
        self.bundle("second", "shared", files=[("bin/second", b"x" * 8192, 0o755)])
        # call() also checks for empty stdout and an unchanged tree, including
        # the original base payload, database records, modes and inode numbers.
        seen = self.short_write_events("first", "second")
        created = [b"db.lck", b"shared", b"shared-1-1", b"first", b"first-1-1", b"second"]
        self.assertEqual([name for mask, name in seen if mask == IN_CREATE], created)
        self.assertEqual([name for mask, name in seen if mask == IN_DELETE], created[::-1])
        for name in b"shared", b"first":
            self.assertLess(seen.index((IN_MODIFY, name)), seen.index((IN_CREATE, name + b"-1-1")))
        write = seen.index((IN_MODIFY, b"second"))
        self.assertLess(seen.index((IN_CREATE, b"first-1-1")), write)
        self.assertLess(write, seen.index((IN_DELETE, b"second")))
        self.call("-S", "--noconfirm", "first", "second",
                  output="installed shared 1-1\ninstalled first 1-1\ninstalled second 1-1\n")
        self.call("-Qqkk")


if __name__ == "__main__":
    unittest.main()
