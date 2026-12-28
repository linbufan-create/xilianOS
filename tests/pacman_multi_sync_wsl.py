# SPDX-License-Identifier: GPL-3.0-only
"""Exercise multi-target offline sync with the production i386 pacman ELF in WSL."""
import ctypes
import os
import struct
import unittest

import pacman_search_wsl as search
import pacman_sync_wsl as sync


class MultiSync(unittest.TestCase):
    # call() checks rejected requests against the complete private /tmp tree,
    # including file bytes, inode identities, timestamps, modes and link counts.
    setUp = sync.OfflineSync.setUp
    bundle = sync.OfflineSync.bundle
    call = sync.OfflineSync.call
    snapshot = search.RepositoryQueries.snapshot
    query = search.RepositoryQueries.query

    def install(self, *names, **kwargs):
        self.call("-S", "--noconfirm", *names, **kwargs)

    def watch(self, *folders):
        libc = ctypes.CDLL(None)
        fd = libc.inotify_init1(os.O_NONBLOCK | os.O_CLOEXEC)
        self.assertGreaterEqual(fd, 0)
        self.addCleanup(os.close, fd)
        watches = []
        for directory, mask in folders:
            wd = libc.inotify_add_watch(fd, os.fsencode(directory), mask)
            self.assertGreaterEqual(wd, 0)
            watches.append(wd)
        return fd, watches

    def test_single_scan_under_one_lock_with_shared_dependencies(self):
        self.bundle("alpha", "core=1.10", "tools", gzip=True, stem="z")
        self.bundle("zulu", "tools", stem="a")
        self.bundle("tools", "core>=1.9")
        self.bundle("core", version="1.10-2", gzip=True)
        self.bundle("extra")
        before = sync.tree(self.root)
        archives = sorted(p.name for p in self.repo.iterdir())

        # Observe the actual lock, archive opens and payload creation in one
        # event stream. Close notifications prevent adjacent opens coalescing.
        opened, closed = 0x20, 0x10
        create, delete = sync.IN_CREATE, sync.IN_DELETE
        fd, (db, repo, payload) = self.watch((self.lock.parent, create | delete),
                                            (self.repo, opened | closed), (self.bin, create))
        self.call("--sync", "--noconfirm", "zulu", "alpha", "tools",
                  output="installed core 1.10-2\ninstalled tools 1-1\n"
                         "installed zulu 1-1\ninstalled alpha 1-1\n")
        data = os.read(fd, 65536)
        header = struct.Struct("=iIII")
        events = []
        while data:
            wd, flags, _, length = header.unpack_from(data)
            name = data[header.size:header.size + length].rstrip(b"\0").decode("ascii")
            data = data[header.size + length:]
            if name and flags != closed:
                events.append((wd, flags, name))
        self.assertEqual(events[0], (db, create, "db.lck"))
        self.assertCountEqual(events[1:1+len(archives)], [(repo, opened, f) for f in archives])
        order = ["core", "tools", "zulu", "alpha"]
        self.assertEqual(events[1+len(archives):],
                         [(payload, create, f) for f in order] + [(db, delete, "db.lck")])
        self.query("-Q", output="alpha 1-1\ncore 1.10-2\ntools 1-1\nzulu 1-1\n")
        self.query("-Qqkk")
        self.call("-R", "--noconfirm", "tools", reject=True)
        for name in reversed(order):
            version = "1.10-2" if name == "core" else "1-1"
            self.assertEqual((self.bin / name).read_bytes(), f"{name} {version}".encode())
            self.call("-R", "--noconfirm", name, output=f"removed {name} {version}\n")
        self.assertEqual(sync.tree(self.root), before)

    def test_eight_explicit_targets_with_shared_provider(self):
        names = [f"p{i}" for i in range(8)]
        self.bundle(names[0])
        for name in names[1:]:
            self.bundle(name, names[0])
        too_many = "expected 1 to 8 offline targets"
        self.install(*names, "ninth", error=too_many)
        self.bundle("ninth")
        self.install(*names, "ninth", error=too_many)
        self.install(*names, error="cannot read offline repository")
        (self.repo / "ninth.pkg.tar").unlink()
        self.install(*reversed(names), output="installed p0 1-1\n" +
                     "".join(f"installed {name} 1-1\n" for name in reversed(names[1:])))
        self.query("-Qqkk")

    def test_reject_duplicate_unknown_and_invalid_names(self):
        self.bundle("hello", "data")
        self.bundle("data")
        for name in ("hello", "data"):
            self.install("hello", "data", name, error=f"duplicate target: {name}")
        for name in ("missing", "Hello"):
            self.install("hello", "data", name, error=f"target not found: {name}")
        for bad in ("data=1", "../data", "", "x" * 24):
            with self.subTest(bad=bad):
                self.install("hello", "data", bad, reject=True)
        self.call("-S", "hello", "data", reject=True)
        self.install("hello", "data", output="installed data 1-1\ninstalled hello 1-1\n")

    def test_no_partial_install_on_lock_or_bad_repository(self):
        self.bundle("first")
        self.bundle("last")
        self.lock.write_bytes(b"busy")
        self.install("first", "last", reject=True)
        self.lock.unlink()
        broken = self.bundle("other", gzip=True)
        broken.write_bytes(broken.read_bytes()[:-4])
        self.install("first", "last", reject=True)
        broken.unlink()
        duplicate = self.bundle("last", version="2-1", stem="extra")
        self.install("first", "last", reject=True)
        duplicate.unlink()
        self.install("first", "last", output="installed first 1-1\ninstalled last 1-1\n")

    def test_cycle_or_unsatisfied_constraint_on_later_target(self):
        self.bundle("ok", "core>=1")
        self.bundle("core")
        self.bundle("later", "dep")
        for requirement in ("unknown", "later", "core>=2"):
            with self.subTest(requirement=requirement):
                self.bundle("dep", requirement)
                self.install("ok", "later", reject=True)
        self.bundle("dep", "core=1")
        self.install("ok", "later", output="installed core 1-1\ninstalled ok 1-1\n"
                     "installed dep 1-1\ninstalled later 1-1\n")

    def test_file_collision_across_independent_targets(self):
        self.bundle("one", "base")
        self.bundle("base")
        for name in ("one", "base"):
            with self.subTest(collision=name):
                self.bundle("two", files=[(f"bin/{name}", b"collision", 0o644)])
                self.install("one", "two", reject=True)
        self.bundle("two")
        (self.bin / "two").write_bytes(b"unmanaged")
        self.install("one", "two", reject=True)

    def test_needed_skips_equal_without_replacing_existing_member(self):
        self.bundle("core", version="1.10-1")
        self.bundle("editor", "core=1.10")
        self.install("core", output="installed core 1.10-1\n")
        self.bundle("core", version="01.010-001")
        before = sync.tree(self.root)
        self.install("editor", "core", reject=True)
        warning = "warning: core-1.10-1 is up to date -- skipping\n"
        self.install("--needed", "editor", "core", output=warning + "installed editor 1-1\n")
        after = sync.tree(self.root)
        # The one new package directory contributes one link to db/local.
        parent = self.local.relative_to(self.root)
        mode, inode, links, content = before[parent]
        before[parent] = mode, inode, links + 1, content
        for path, value in before.items():
            self.assertEqual(after[path], value, path)
        self.install("--needed", "core", "editor", output=warning +
                     "warning: editor-1-1 is up to date -- skipping\n there is nothing to do\n")
        self.assertEqual(sync.tree(self.root), after)
        self.query("-Qqkk")

    def test_reject_bad_later_targets_before_skip_output_or_transient_writes(self):
        self.bundle("keep")
        self.install("keep", output="installed keep 1-1\n")
        self.bundle("fresh", "keep")
        self.bundle("loop", "other")
        self.bundle("other", "loop")
        self.bundle("broken", "keep>=2")
        changes = sync.IN_MODIFY | sync.IN_CREATE | sync.IN_DELETE
        fd, _ = self.watch((self.bin, changes), (self.local, changes))
        for bad in ("missing", "keep", "fresh", "loop", "broken"):
            with self.subTest(bad=bad):
                self.install("--needed", "keep", "fresh", bad, reject=True)
        (self.repo / "other.pkg.tar").write_bytes(b"bad package")
        self.install("--needed", "keep", "fresh", reject=True)
        with self.assertRaises(BlockingIOError):
            os.read(fd, 65536)

    def test_installed_provider_cannot_be_replaced_by_batch(self):
        self.bundle("lib", version="2-1")
        self.install("lib", output="installed lib 2-1\n")
        self.bundle("reader", "lib>=2")
        self.bundle("writer", "lib>=3")
        for version in ("3-1", "1-1"):
            self.bundle("lib", version=version)
            for names in (("lib", "reader"), ("reader", "lib")):
                with self.subTest(version=version, names=names):
                    self.install(*names, reject=True)
                    self.install("--needed", *names, reject=True)
        self.bundle("lib", version="3-1")
        self.install("reader", "writer", reject=True)
        self.install("--needed", "reader", "writer", reject=True)
        self.bundle("writer", "lib>=2")
        self.install("reader", "writer", output="installed reader 1-1\ninstalled writer 1-1\n")
        self.query("-Qu", output="lib 2-1 -> 3-1\n")
        self.query("-Qqkk")

    def test_named_and_archive_groups_require_confirmation(self):
        one = self.bundle("one")
        two = self.bundle("two")
        usage = "invalid option: specify --noconfirm and 1 to 8 local archives"
        self.call("-U", one, two, error=usage)
        self.call("-U", "--noconfirm", error=usage)
        self.call("-U", "--noconfirm", one, two, output="installed one 1-1\ninstalled two 1-1\n")
        self.call("-R", "--noconfirm", "one", "two", output="removed one 1-1\nremoved two 1-1\n")
        self.install("one", "two", output="installed one 1-1\ninstalled two 1-1\n")
        named = "invalid option: specify --noconfirm and at least one package name"
        self.call("-R", "one", "two", error=named)
        self.call("-R", "--noconfirm", error=named)
        self.call("-R", "--noconfirm", "one", "missing", reject=True)
        self.query("-Qqkk")
        self.call("-R", "--noconfirm", "one", "two", output="removed one 1-1\nremoved two 1-1\n")
        self.assertFalse(list(self.bin.iterdir()) or list(self.local.iterdir()))


if __name__ == "__main__":
    unittest.main()
