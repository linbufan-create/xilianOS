# SPDX-License-Identifier: GPL-3.0-only
"""Run the production i386 pacman -D against private local databases in WSL."""
import os
import shutil
import struct
import unittest

import pacman_check_wsl as check
import pacman_multi_sync_wsl as multi
import pacman_reason_wsl as reasons
import pacman_sync_wsl as sync


DEPEND = b"%REASON%\n1\n\n"
DEPS = ("--noconfirm", "--asdeps")
EXPLICIT = ("--noconfirm", "--asexplicit")
ATTRIB, CLOSE_WRITE, OPEN, MOVED_FROM, MOVED_TO = 4, 8, 0x20, 0x40, 0x80
CREATE, DELETE, MODIFY = sync.IN_CREATE, sync.IN_DELETE, sync.IN_MODIFY


class Database(unittest.TestCase):
    call = sync.OfflineSync.call
    watch = multi.MultiSync.watch
    query = reasons.InstallReasons.query
    snapshot = reasons.InstallReasons.snapshot

    def setUp(self):
        sync.OfflineSync.setUp(self)
        sync.OfflineSync.bundle(self, "core", gzip=True)
        sync.OfflineSync.bundle(self, "tools", "core>=1", files=check.TOOLS)
        self.call("-S", "--noconfirm", "tools",
                  output="installed core 1-1\ninstalled tools 1-1\n")
        self.record = self.local / "tools-1-1"
        self.desc = self.record / "desc"
        self.files = self.record / "files"

    def monitor(self, directory, payload=False):
        # Record lock lifetime and publication in a single ordered stream.
        # The test's own snapshots open payloads, so only request OPEN when
        # the guest runs between snapshots without any other tree reads.
        changes = CREATE | DELETE | MODIFY | ATTRIB | CLOSE_WRITE | MOVED_FROM | MOVED_TO
        return self.watch((self.lock.parent, CREATE | DELETE), (directory, changes),
                          (self.bin, changes | (OPEN if payload else 0)))

    def events(self, monitor):
        fd, (db, record, files) = monitor
        data = os.read(fd, 65536)
        header = struct.Struct("=iIII")
        events = []
        while data:
            wd, mask, cookie, size = header.unpack_from(data)
            name = data[header.size:header.size + size].rstrip(b"\0").decode("ascii")
            data = data[header.size + size:]
            if wd == files and not name:  # The directory itself can be opened.
                continue
            events.append((wd, mask, name, cookie))
        self.assertEqual(events[0], (db, CREATE, "db.lck", 0))
        self.assertEqual(events[-1], (db, DELETE, "db.lck", 0))
        for wd, _, _, _ in events[1:-1]:
            self.assertEqual(wd, record, events)
        return [(mask, name, cookie) for _, mask, name, cookie in events[1:-1]]

    def change(self, name, flags, op="-D"):
        desc = self.local / f"{name}-1-1/desc"
        old = desc.read_bytes()
        prefix = f"%NAME%\n{name}\n\n%VERSION%\n1-1\n\n".encode("ascii")
        self.assertTrue(old.startswith(prefix))
        dependency = flags == DEPS
        expected = prefix + (DEPEND if dependency else b"") + old[len(prefix):].removeprefix(DEPEND)
        label = "installed as dependency" if dependency else "explicitly installed"
        before = sync.tree(self.root)
        # Keep the old inode open: successful replacement detaches it while
        # a same-reason request must leave it linked and create no temp.
        with desc.open("rb") as handle:
            monitor = self.monitor(desc.parent, payload=True)
            self.call(op, *flags, name, output=f"{name}: install reason has been set to '{label}'\n")
            events = self.events(monitor)
            self.assertEqual(handle.read(), old)
            self.assertEqual(os.fstat(handle.fileno()).st_nlink, int(expected == old))
        after = sync.tree(self.root)
        if expected == old:
            self.assertEqual(events, [])
            self.assertEqual(after, before)
            return
        self.assertEqual(events[0], (CREATE, ".reason", 0))
        self.assertIn((MODIFY, ".reason", 0), events)
        cookie = events[-1][2]
        self.assertNotEqual(cookie, 0)
        self.assertEqual(events[-2:], [(MOVED_FROM, ".reason", cookie),
                                      (MOVED_TO, "desc", cookie)])
        self.assertTrue(all(name == ".reason" for _, name, _ in events[:-1]), events)
        self.assertEqual(desc.read_bytes(), expected)
        key = desc.relative_to(self.root)
        old_mode, _, links, _ = before.pop(key)
        new_mode, _, new_links, _ = after.pop(key)
        self.assertEqual((new_mode, new_links), (old_mode, links))
        self.assertEqual(after, before)  # Includes files, the payload and all other packages.

    def test_both_directions_noops_and_removal(self):
        # A local metadata update must work without an offline repository.
        for archive in self.repo.iterdir():
            archive.unlink()
        self.repo.rmdir()
        self.change("core", DEPS)
        self.change("tools", EXPLICIT)
        self.change("core", EXPLICIT, "--database")
        self.change("tools", DEPS)
        self.query("-Qeq", output="core\n")
        self.query("-Qdt", output="tools 1-1\n")
        self.query("-Qqkk")
        self.call("-R", "--noconfirm", "core", reject=True)
        self.change("tools", EXPLICIT, "--database")
        self.change("core", DEPS)
        self.query("-Qdt", fail=True)
        self.call("-R", "--noconfirm", "tools", output="removed tools 1-1\n")
        self.query("-Qdt", output="core 1-1\n")
        self.call("-R", "--noconfirm", "core", output="removed core 1-1\n")
        self.assertFalse(list(self.local.iterdir()))

    def test_metadata_only_preserves_existing_damage(self):
        data = self.bin / "data"
        data.write_bytes(check.DATA[:-1] + b"!")
        self.change("tools", DEPS)
        self.query("-Qkk", "tools", output=check.ALTERED,
                   error=f"warning: tools: {data} (checksum mismatch)")
        self.call("-R", "--noconfirm", "tools", reject=True)

    def test_invalid_usage_and_unknown_names(self):
        for args in [(), DEPS, ("--noconfirm", "tools"), ("--asdeps", "tools"),
                     (*DEPS, "--asexplicit", "tools"), (*EXPLICIT, "--asdeps", "tools"),
                     (*DEPS, "tools", "core"), (*DEPS, "tools", "tools"),
                     (*DEPS, "tools", "missing"), (*DEPS, "absent"), (*DEPS, ""),
                     (*DEPS, "../tools"), (*DEPS, "tools>=1"), (*DEPS, "x"*24),
                     ("--noconfirm", "--asdeps=1", "tools")]:
            with self.subTest(args=args):
                self.call("-D", *args, reject=True)
        for option in ("--file", "--print", "--needed", "--quiet", "--info",
                       "--list", "--search", "--deps", "--explicit", "-Q", "-R", "-S", "-U"):
            with self.subTest(option=option):
                self.call("--database", *DEPS, option, "tools", reject=True)

    def test_foreign_lock_and_alternate_database(self):
        self.lock.write_bytes(b"held by another writer")
        before = self.snapshot()
        for flags in (DEPS, EXPLICIT):
            self.call("-D", *flags, "tools", reject=True)
        self.assertEqual(self.snapshot(), before)
        self.lock.unlink()
        # Both databases contain a valid, writable target. Looking in the
        # wrong database must not pass this test via "package not found".
        other = self.root / "different"
        shutil.copytree(self.lock.parent, other)
        self.call("-D", "--dbpath", other, *DEPS, "tools", reject=True)
        self.call("-D", "--root", f"{self.root}/bin/..", *DEPS, "tools", reject=True)

    def test_staged_mode_must_not_widen_permissions(self):
        # The private desc is narrower than this guest's 0644 staging mode.
        # Detect the mismatch before publication and remove only the stage.
        self.desc.chmod(0o600)
        monitor = self.monitor(self.record)
        self.call("-D", *DEPS, "tools", reject=True)
        events = self.events(monitor)
        self.assertEqual(events[0], (CREATE, ".reason", 0))
        self.assertEqual(events[-1], (DELETE, ".reason", 0))
        self.assertTrue(all(name == ".reason" for _, name, _ in events))

    def test_bootstrap_and_legacy_records_are_not_editable(self):
        check.Fingerprints.bootstrap(self)
        self.query("-Qqkk", "pacman")
        sync.local_record(self.local, "legacy", "1-1", ["bin/legacy"])
        self.query("-Qeq", "legacy", "pacman", output="legacy\npacman\n")
        for name in ("pacman", "legacy"):
            for flags in (DEPS, EXPLICIT):
                with self.subTest(name=name, flags=flags):
                    self.call("-D", *flags, name, reject=True)

    def test_malformed_records_even_when_reason_looks_unchanged(self):
        good = self.desc.read_bytes()
        files = self.files.read_bytes()
        for path, cases in [(self.desc, [b"", good[:-1], good + b"junk\n",
                                         good.replace(b"%DEPENDS%", DEPEND*2 + b"%DEPENDS%"),
                                         good.replace(b"%DEPENDS%", b"%REASON%\n0\n\n%DEPENDS%"),
                                         good.replace(b"core>=1", b"core>"),
                                         good.replace(b"bin/tool", b"bin/other"),
                                         good.split(b"%XOSFILES%")[0]]),
                            (self.files, [files[:-1], files + b"\n",
                                          files.replace(b"bin/tool", b"bin/other")])]:
            original = path.read_bytes()
            for raw in cases:
                with self.subTest(record=path.name, raw=raw):
                    self.assertNotEqual(raw, original)
                    path.write_bytes(raw)
                    for flags in (DEPS, EXPLICIT):
                        self.call("-D", *flags, "tools", reject=True)
                    path.write_bytes(original)

    def test_linked_metadata_and_redirected_package_directory(self):
        for path in (self.desc, self.files, self.record):
            real = self.root / ("real-" + path.name)
            path.rename(real)
            path.symlink_to(real)
            with self.subTest(symlink=path.name):
                self.call("-D", *DEPS, "tools", reject=True)
            path.unlink()
            real.rename(path)
        for path in (self.desc, self.files):
            alias = self.root / "another-link"
            os.link(path, alias)
            with self.subTest(hardlink=path.name):
                self.call("-D", *DEPS, "tools", reject=True)
            alias.unlink()

    def test_foreign_entry_and_staging_collision_are_preserved(self):
        for leaf in ("unexpected", ".reason"):
            path = self.record / leaf
            path.write_bytes(b"do not replace")
            with self.subTest(leaf=leaf):
                self.call("-D", *DEPS, "tools", reject=True)
            path.unlink()
        (self.record / ".reason").symlink_to(self.conf)
        self.call("-D", *DEPS, "tools", reject=True)

    def test_short_stage_write_never_publishes(self):
        for name, flags in (("tools", DEPS), ("core", EXPLICIT)):
            with self.subTest(name=name):
                directory = self.local / f"{name}-1-1"
                monitor = self.monitor(directory)
                self.call("-D", *flags, name, limit=17, reject=True)
                # RLIMIT_FSIZE permits part of the staged record. Prove
                # failure happened during writing, not during preflight.
                events = self.events(monitor)
                self.assertEqual(events[0], (CREATE, ".reason", 0))
                self.assertIn((MODIFY, ".reason", 0), events)
                self.assertEqual(events[-1], (DELETE, ".reason", 0))
                self.assertTrue(all(path == ".reason" for _, path, _ in events))
                self.assertFalse((directory / ".reason").exists())
        self.query("-Qqkk")


if __name__ == "__main__":
    unittest.main()
