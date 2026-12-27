# SPDX-License-Identifier: GPL-3.0-only
"""Test grouped removals with the production i386 pacman ELF in a private WSL tree."""
import os
import struct
import unittest

import pacman_multi_sync_wsl as multi
import pacman_sync_wsl as sync


IN_CLOSE_NOWRITE, IN_ISDIR = 0x10, 0x40000000


class MultiRemove(unittest.TestCase):
    setUp = sync.OfflineSync.setUp
    bundle = sync.OfflineSync.bundle
    call = sync.OfflineSync.call
    watch = multi.MultiSync.watch

    def install(self, name, *deps, version="1-1", files=None):
        path = self.bundle(name, *deps, version=version, files=files)
        self.call("-U", "--noconfirm", path, output=f"installed {name} {version}\n")

    def events(self, fd, payload):
        # Read after the child exits. Ignore nameless watch notifications and
        # the reserved restore-mode probe. Keep the action on directories.
        header = struct.Struct("=iIII")
        result = []
        while True:
            try:
                data = os.read(fd, 65536)
            except BlockingIOError:
                return result
            while data:
                wd, flags, _, length = header.unpack_from(data)
                self.assertGreaterEqual(wd, 0, "inotify queue overflow")
                name = data[header.size:header.size + length].rstrip(b"\0").decode("ascii")
                data = data[header.size + length:]
                if name and (wd, name) != (payload, ".pm-mode"):
                    result.append((wd, flags & ~IN_ISDIR, name))

    def refuse(self, *names, confirm=True):
        # call() compares bytes, inode identities, link counts, modes and file
        # timestamps. Also catch transient deletes, even inside package records.
        folders = (self.bin, self.local, *self.local.iterdir())
        fd, watches = self.watch(*[(directory, sync.IN_DELETE) for directory in folders])
        options = ["--noconfirm"] if confirm else []
        self.call("-R", *options, *names, reject=True)
        self.assertEqual(self.events(fd, watches[0]), [])

    def test_stable_consumer_first_order_under_one_lock(self):
        self.install("core", version="1.10-2")
        self.install("plugin", "core=1.10")
        self.install("ui", "core>=1.9")
        self.install("editor", "plugin", "ui")
        self.install("printer", "core<2")
        self.install("docs")
        # Reconsider earlier blocked targets after each removal. "docs" is
        # always ready, but "core" wins as soon as its final consumer leaves.
        names = ["core", "editor", "ui", "plugin", "printer", "docs"]
        order = ["editor", "ui", "plugin", "printer", "core", "docs"]
        create, delete = sync.IN_CREATE, sync.IN_DELETE
        mask = delete | IN_CLOSE_NOWRITE
        fd, (db, local, payload, *entries) = self.watch(
            (self.lock.parent, create | delete), (self.local, delete), (self.bin, mask),
            *((directory, mask) for directory in self.local.iterdir()))
        records = [(name, "1.10-2" if name == "core" else "1-1") for name in order]
        self.call("-R", "--noconfirm", *names,
                  output="".join(f"removed {name} {ver}\n" for name, ver in records))
        events = self.events(fd, payload)
        self.assertEqual([e for e in events if e[0] == db], [(db, create, "db.lck"),
                                                            (db, delete, "db.lck")])
        self.assertEqual((events[0][0], events[-1][0]), (db, db))
        first = next(i for i, (_, action, _) in enumerate(events) if action == delete)
        for wd in entries:
            for member in ("desc", "files"):
                self.assertIn((wd, IN_CLOSE_NOWRITE, member), events[:first])
        for name in names:
            self.assertIn((payload, IN_CLOSE_NOWRITE, name), events[:first])
        self.assertEqual([e for e in events if e[0] == local],
                         [(local, delete, f"{name}-{ver}") for name, ver in records])
        self.assertEqual([e for e in events if e[:2] == (payload, delete)],
                         [(payload, delete, name) for name in order])
        self.assertEqual(sync.tree(self.local), {})
        self.assertEqual(sync.tree(self.bin), {})

    def test_external_dependent_blocks_group_and_provider_is_not_implicit(self):
        self.install("core", version="1.10-2")
        before = sync.tree(self.local), sync.tree(self.bin)
        self.install("reader", "core>=1.9")
        self.install("writer", "core=1.10")
        self.refuse("reader", "core")
        self.refuse("core", "writer")
        self.call("-R", "--noconfirm", "writer", "reader",
                  output="removed writer 1-1\nremoved reader 1-1\n")
        self.assertEqual((sync.tree(self.local), sync.tree(self.bin)), before)
        self.call("-Qqkk")

    def test_eight_full_snapshots_and_ninth_target_refused(self):
        self.install("ninth")
        before = sync.tree(self.local), sync.tree(self.bin)
        names = [f"p{i}" for i in range(8)]
        for i, name in enumerate(names):
            files = [(f"bin/{name}-{j}", bytes([8 * i + j]) * 8192, 0o644 if j % 2 else 0o755)
                     for j in range(8)]
            self.install(name, files=files)
        self.refuse(*names, "ninth")
        last = self.bin / "p7-7"
        data = last.read_bytes()
        last.write_bytes(data[:-1] + b"!")
        self.refuse(*names)
        last.write_bytes(data)
        self.call("-R", "--noconfirm", *names,
                  output="".join(f"removed {name} 1-1\n" for name in names))
        self.assertEqual((sync.tree(self.local), sync.tree(self.bin)), before)

    def test_exact_distinct_names_confirmation_and_lock(self):
        self.install("one")
        self.install("two")
        for bad in ("one", "two", "missing", "Two", "two=1", "../two", "", "x" * 24):
            with self.subTest(target=bad):
                self.refuse("one", "two", bad)
        self.refuse()
        self.refuse("one", "two", confirm=False)
        self.lock.write_bytes(b"busy")
        self.refuse("one", "two")
        self.lock.unlink()
        probe = self.bin / ".pm-mode"
        probe.write_bytes(b"occupied")
        self.refuse("one", "two")
        probe.unlink()
        self.call("--remove", "--noconfirm", "one", "two",
                  output="removed one 1-1\nremoved two 1-1\n")

    def test_last_payload_must_be_unchanged_and_exclusively_owned(self):
        self.install("first")
        self.install("last", files=[("bin/a", b"tool", 0o755), ("bin/z", b"data", 0o644)])
        path = self.bin / "z"
        path.write_bytes(b"Data")
        self.refuse("first", "last")
        path.write_bytes(b"data")
        path.chmod(0o600)
        self.refuse("first", "last")
        path.chmod(0o644)
        saved = path.rename(self.root / "saved")
        self.refuse("first", "last")
        path.symlink_to(saved)
        self.refuse("first", "last")
        path.unlink()
        os.link(saved, path)
        self.refuse("first", "last")
        saved.unlink()
        self.call("-Qqkk")
        owner = sync.local_record(self.local, "other", "1-1", ["bin/z"])
        self.refuse("first", "last")
        owner.rename(self.root / "other")
        self.call("-R", "--noconfirm", "first", "last",
                  output="removed first 1-1\nremoved last 1-1\n")

    def test_two_selected_owners_and_cycle_after_ready_leaf(self):
        self.install("leaf")
        self.install("left", files=[("bin/a", b"shared", 0o755)])
        self.install("right", "left", files=[("bin/b", b"shared", 0o755)])
        names = ["leaf", "left", "right"]
        # Legacy single-file records bind the bytes and mode, but not the
        # pathname. Both fingerprints still match after redirecting "right".
        files = self.local / "right-1-1/files"
        original = files.read_bytes()
        files.write_bytes(b"%FILES%\nbin/a\n\n")
        self.refuse(*names)
        files.write_bytes(original)
        # An externally edited database can contain a cycle. A ready leaf
        # must stay intact if the remaining targets cannot be ordered.
        desc = self.local / "left-1-1/desc"
        original = desc.read_bytes()
        desc.write_bytes(original.replace(b"%XOSFILE%", b"%DEPENDS%\nright\n\n%XOSFILE%"))
        self.call("-Qqkk")
        self.refuse(*names)
        desc.write_bytes(original)
        self.call("-R", "--noconfirm", *names,
                  output="removed leaf 1-1\nremoved right 1-1\nremoved left 1-1\n")

    def test_last_record_checked_before_any_delete(self):
        self.install("first")
        self.install("last")
        record = self.local / "last-1-1"
        for member in ("desc", "files"):
            path = record / member
            original = path.read_bytes()
            path.write_bytes(original + b"\n")
            self.refuse("first", "last")
            path.write_bytes(original)
        extra = record / "extra"
        extra.write_bytes(b"unmanaged")
        self.refuse("first", "last")
        extra.unlink()
        self.call("-R", "--noconfirm", "first", "last",
                  output="removed first 1-1\nremoved last 1-1\n")


if __name__ == "__main__":
    unittest.main()
