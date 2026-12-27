# SPDX-License-Identifier: GPL-3.0-only
"""Run real i386 pacman -U/-Q/-R in a private WSL tree, including short writes."""
from io import BytesIO
import os
from pathlib import Path
import resource
import signal
import stat
import subprocess
import tarfile
from tempfile import TemporaryDirectory
import unittest


IMAGE = Path(__file__).resolve().parents[1] / "build/pacman.elf"
PAYLOAD = b"xilian\0test\n" + bytes(range(256)) * 19


def tree(root):
    # Ignore directory timestamps (lock creation/removal) and access times.
    # Do not follow symlinks, including those deliberately made by a test.
    result = {}
    for path in root.rglob("*"):
        st = path.lstat()
        data = None
        if stat.S_ISREG(st.st_mode):
            data = (path.read_bytes(), st.st_mtime_ns)
        if stat.S_ISLNK(st.st_mode):
            data = os.readlink(path)
        result[path.relative_to(root)] = st.st_mode, st.st_ino, st.st_nlink, data
    return result


class LocalTransactions(unittest.TestCase):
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
        self.lock = self.db / "db.lck"
        self.bin = self.root / "bin"
        self.bin.mkdir()
        self.payload = self.bin / "abc"
        self.record = self.local / "abc-1.2-3"
        self.desc = self.record / "desc"
        self.files = self.record / "files"
        self.conf = self.root / "conf"
        self.conf.write_text("[options]\n")
        self.paths = ["-r", self.root, "-b", self.db, "--config", self.conf]
        self.archive = self.root / "package.pkg.tar"
        self.package()
        self.install = ["-U", "--noconfirm", *self.paths, self.archive]
        self.remove = ["-R", "--noconfirm", *self.paths, "abc"]

    def package(self, payload=PAYLOAD, mode=0o755, version="1.2-3", filename="bin/abc"):
        info = f"pkgname = abc\npkgver = {version}\narch = i386\n".encode()
        with tarfile.open(self.archive, "w", format=tarfile.USTAR_FORMAT) as tar:
            for path, data, perm in [(".PKGINFO", info, 0o644), (filename, payload, mode)]:
                entry = tarfile.TarInfo(path)
                entry.size = len(data)
                entry.mode = perm
                tar.addfile(entry, BytesIO(data))

    def call(self, args, *, reject=False, limit=None):
        # Apply a file-size limit only to this guest. Ignore SIGXFSZ in that
        # process so write() can return a short count or EFBIG to libalpm.
        def short_write():
            signal.signal(signal.SIGXFSZ, signal.SIG_IGN)
            resource.setrlimit(resource.RLIMIT_FSIZE, (limit, limit))

        before = tree(self.root) if reject else None
        p = subprocess.run([self.binary, *args], cwd=self.root, timeout=5,
                           capture_output=True, text=True, stdin=subprocess.DEVNULL,
                           umask=0o022, preexec_fn=short_write if limit is not None else None)
        if reject:
            self.assertGreater(p.returncode, 0, p)
            self.assertEqual(tree(self.root), before, p)
        else:
            self.assertEqual(p.returncode, 0, p)
            self.assertFalse(self.lock.exists())
            self.assertEqual(p.stderr, "", p)
            if args[0] == "-U":
                self.assertEqual(p.stdout, "installed abc 1.2-3\n")
            if args[0] == "-R":
                self.assertEqual(p.stdout, "removed abc 1.2-3\n")
        return p.stdout

    def test_round_trip(self):
        for mode in (0o755, 0o644):
            with self.subTest(mode=mode):
                self.package(mode=mode)
                before = tree(self.root)
                self.call(self.install)
                self.assertEqual(self.payload.read_bytes(), PAYLOAD)
                self.assertEqual(stat.S_IMODE(self.payload.stat().st_mode), mode)
                self.assertEqual(self.files.read_text(), "%FILES%\nbin/abc\n\n")
                self.assertRegex(self.desc.read_text(),
                                 r"\A%NAME%\nabc\n\n%VERSION%\n1\.2-3\n\n%XOSFILE%\n"
                                 rf"{len(PAYLOAD)} {mode} [0-9]+\n\n\Z")
                self.assertEqual(self.call(["-Q", *self.paths]), "abc 1.2-3\n")
                self.assertEqual(self.call(["-Ql", *self.paths, "abc"]), f"abc {self.payload}\n")
                self.call(self.remove)
                self.assertEqual(tree(self.root), before)
                self.call(["-Q", *self.paths, "abc"], reject=True)
                self.call(self.remove, reject=True)

    def test_collision(self):
        self.payload.write_bytes(b"existing")
        self.call(self.install, reject=True)
        self.payload.unlink()
        self.call(self.install)
        self.call(self.install, reject=True)
        self.package(version="1.2-4", filename="bin/other")
        self.call(self.install, reject=True)

    def test_shared_owner(self):
        owner = self.local / "owner-1-1"
        owner.mkdir()
        (owner / "desc").write_text("%NAME%\nowner\n\n%VERSION%\n1-1\n\n")
        listing = owner / "files"
        listing.write_text("%FILES%\nbin/abc\n\n")
        self.call(self.install, reject=True)
        listing.write_text("%FILES%\nbin/other\n\n")
        self.call(self.install)
        listing.write_text("%FILES%\nbin/abc\n\n")
        self.call(self.remove, reject=True)

        for alias in ("bin//abc", "bin/./abc", "/bin/abc", "lib/../bin/abc"):
            listing.write_text(f"%FILES%\n{alias}\n\n")
            self.call(self.remove, reject=True)

    def test_root_alias(self):
        child = self.root / "child"
        child.mkdir()
        link = self.root / "link"
        link.symlink_to(child)
        self.call(["-U", "--noconfirm", "-r", str(link) + "/..", "-b", self.db,
                   "--config", self.conf, self.archive], reject=True)

    def test_reserved_and_invalid_archive(self):
        self.package(filename="bin/pacman")
        self.call(self.install, reject=True)
        self.package(filename="bin/../conf")
        self.call(self.install, reject=True)
        self.package()
        redirected = self.root / "copy.pkg.tar"
        self.archive.rename(redirected)
        self.archive.symlink_to(redirected)
        self.call(self.install, reject=True)
        self.archive.unlink()
        self.archive.write_bytes(redirected.read_bytes()[:1536])
        self.call(self.install, reject=True)

    def test_lock(self):
        self.lock.write_bytes(b"busy")
        self.call(self.install, reject=True)
        self.lock.unlink()
        self.call(self.install)
        self.lock.write_bytes(b"busy")
        self.call(self.remove, reject=True)

    def test_short_write_rollback(self):
        # Limit a multi-block payload, then let the payload fit but truncate desc.
        for data, limit in [(PAYLOAD, 4100), (b"x", 3)]:
            with self.subTest(limit=limit):
                self.package(payload=data)
                self.call(self.install, reject=True, limit=limit)
                self.call(self.install)
                self.call(self.remove)

    def test_payload_integrity(self):
        self.call(self.install)
        self.payload.write_bytes(PAYLOAD[:-1] + b"!")
        self.call(self.remove, reject=True)
        self.payload.write_bytes(PAYLOAD)
        self.payload.chmod(0o644)
        self.call(self.remove, reject=True)
        self.payload.unlink()
        self.call(self.remove, reject=True)

    def test_foreign_and_changed_records(self):
        self.call(self.install)
        (self.record / "other").write_bytes(b"keep")
        self.call(self.remove, reject=True)
        (self.record / "other").unlink()
        self.files.write_text("%FILES%\nbin/abc\n../conf\n\n")
        self.call(self.remove, reject=True)
        self.files.write_text("%FILES%\nbin/abc\n\n")
        self.desc.write_text("%NAME%\nabc\n\n%VERSION%\n1.2-3\n\n")
        self.call(self.remove, reject=True)

    def test_symlinks(self):
        linked = self.root / "redirect"
        self.bin.rename(linked)
        self.bin.symlink_to(linked)
        self.call(self.install, reject=True)
        self.bin.unlink()
        linked.rename(self.bin)
        self.call(self.install)
        for path in [self.payload, self.files, self.desc, self.record, self.local]:
            with self.subTest(path=path):
                path.rename(linked)
                path.symlink_to(linked)
                self.call(self.remove, reject=True)
                path.unlink()
                linked.rename(path)
        os.link(self.files, linked)
        self.call(self.remove, reject=True)

    def test_config_dbpath(self):
        # Config alone must not redirect transactions to a second database.
        other = self.root / "other"
        (other / "local").mkdir(parents=True)
        self.conf.write_text(f"[options]\nDBPath = {other}\n")
        args = ["-U", "--noconfirm", "-r", self.root, "--config", self.conf, self.archive]
        self.call(args, reject=True)
        self.conf.write_text(f"[options]\nDBPath = {self.db}\n")
        self.call(args)

    def test_options_and_config(self):
        self.call(["-U", *self.paths, self.archive], reject=True)
        self.call([*self.install, self.archive], reject=True)
        self.call(self.install)
        self.call(["-R", *self.paths, "abc"], reject=True)
        self.call([*self.remove, "abc"], reject=True)
        for invalid in ("[repo]\n", "[options]\nInclude = /unused\n"):
            self.conf.write_text(invalid)
            self.call(self.remove, reject=True)


if __name__ == "__main__":
    unittest.main()
