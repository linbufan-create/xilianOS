# SPDX-License-Identifier: GPL-3.0-only
"""Test grouped -U with the production Linux i386 pacman ELF in private WSL trees."""
import os
import unittest

import pacman_multi_remove_wsl as remove
import pacman_multi_sync_wsl as multi
import pacman_sync_wsl as sync


class MultiUpgrade(unittest.TestCase):
    bundle = sync.OfflineSync.bundle
    call = sync.OfflineSync.call
    watch = multi.MultiSync.watch
    events = remove.MultiRemove.events

    def setUp(self):
        sync.OfflineSync.setUp(self)
        self.incoming = self.root / "incoming"
        self.incoming.mkdir()

    def archive(self, name, *deps, label=None, **kwargs):
        # Deliberately allow paths unrelated to package names and compression.
        return self.bundle(name, *deps, **kwargs).rename(self.incoming / (label or name))

    def refuse(self, *paths, op="-U", options=("--noconfirm",)):
        # call checks exit 1, empty stdout, diagnostics and the entire tree.
        # Also reject changes undone before exit, including an attempted swap.
        dirs = [self.bin, self.local, self.incoming, *self.local.iterdir()]
        mask = sync.IN_CREATE | sync.IN_DELETE | sync.IN_MODIFY
        fd, _ = self.watch(*[(folder, mask) for folder in dirs])
        self.call(op, *options, *paths, reject=True)
        with self.assertRaises(BlockingIOError):
            os.read(fd, 65536)

    def test_explicit_inputs_loaded_once_under_one_lock_without_repository(self):
        core = self.archive("core", version="1.10-2", gzip=True, label="editor.pkg.tar")
        tools = self.archive("tools", "core=1.10", label="tool kit")
        editor = self.archive("editor", "tools", "core>=1.9", gzip=True, label="a")
        extra = self.archive("extra", "core", label="b")
        inputs = [editor, tools, core, extra]
        (self.repo / "broken.pkg.tar").write_bytes(b"not an archive")
        before = sync.tree(self.root)

        # Observe the parent for an open of repo/ itself, not only its files.
        opened, closed = 0x20, remove.IN_CLOSE_NOWRITE
        create, delete = sync.IN_CREATE, sync.IN_DELETE
        fd, (db, src, root, payload) = self.watch(
            (self.lock.parent, create | delete), (self.incoming, opened | closed),
            (self.root, opened), (self.bin, create))
        self.call("--upgrade", "--noconfirm", *inputs,
                  output="installed core 1.10-2\ninstalled tools 1-1\n"
                         "installed editor 1-1\ninstalled extra 1-1\n")
        events = self.events(fd, -1)
        self.assertNotIn((root, opened, "repo"), events)
        changes = [e for e in events if e[0] != root]
        self.assertEqual([e for e in changes if e[0] == db],
                         [(db, create, "db.lck"), (db, delete, "db.lck")])
        self.assertEqual((changes[0][0], changes[-1][0]), (db, db))
        self.assertCountEqual(changes[1:1+2*len(inputs)],
                              [(src, event, p.name) for p in inputs for event in (opened, closed)])
        order = ["core", "tools", "editor", "extra"]
        self.assertEqual(changes[1+2*len(inputs):-1], [(payload, create, n) for n in order])
        self.call("-Qqkk")
        self.call("-T", "core>=1.9", "editor", "tools")
        self.call("-R", "--noconfirm", "editor", "extra", "tools", "core",
                  output="removed editor 1-1\nremoved extra 1-1\n"
                         "removed tools 1-1\nremoved core 1.10-2\n")
        self.assertEqual(sync.tree(self.root), before)

    def test_eight_full_archives_and_ninth_refused(self):
        paths = []
        for i in range(8):
            deps = [f"p{i-1}"] if i else []
            files = [(f"bin/p{i}-{j}", bytes([8*i+j])*8192, 0o755) for j in range(8)]
            paths.append(self.archive(f"p{i}", *deps, files=files, gzip=bool(i % 2)))
        self.refuse(*paths, self.archive("ninth"))
        self.refuse(*paths[:-1], paths[0])
        self.call("-U", "--noconfirm", *reversed(paths),
                  output="".join(f"installed p{i} 1-1\n" for i in range(8)))
        self.assertEqual(len(list(self.bin.iterdir())), 64)
        self.assertEqual((self.bin / "p7-7").read_bytes(), b"?"*8192)
        self.call("-Qqkk")

    def test_missing_dependency_never_pulled_from_repo(self):
        app = self.archive("app", "lib>=1.9")
        other = self.archive("other")
        old = self.archive("lib", version="1.8-1", label="old")
        current = self.bundle("lib", version="1.10-1")
        self.refuse(other, app)
        self.refuse(app, old)
        # Only naming the repository file as an explicit path admits it.
        self.call("-U", "--noconfirm", app, current,
                  output="installed lib 1.10-1\ninstalled app 1-1\n")
        self.call("-Qqkk")

    def test_installed_provider_reused_but_not_upgraded_by_group(self):
        lib = self.archive("lib", version="1.9-1")
        app = self.archive("app", "lib>=1.9")
        other = self.archive("other", "lib<2")
        newer = self.archive("lib", version="1.10-1", label="new")
        later = self.archive("later", "lib>=1.10")
        older = self.archive("lib", version="1.8-1", label="old")
        self.call("-U", "--noconfirm", lib, output="installed lib 1.9-1\n")
        before = sync.tree(self.local / "lib-1.9-1")
        for target in lib, older, newer:
            with self.subTest(target=target):
                self.refuse(target, app)
                self.refuse(app, target)
        self.refuse(app, later)
        self.refuse(later, newer)
        self.call("-U", "--noconfirm", app, other,
                  output="installed app 1-1\ninstalled other 1-1\n")
        self.assertEqual(sync.tree(self.local / "lib-1.9-1"), before)
        self.call("-U", "--noconfirm", newer, output="upgraded lib 1.10-1\n")
        self.call("-Qqkk")

    def test_duplicate_metadata_and_cycles_with_an_independent_leaf(self):
        leaf = self.archive("leaf")
        left = self.archive("left", "right")
        right = self.archive("right", "left")
        self.refuse(leaf, left, right)
        for version in ("1-1", "2-1"):
            duplicate = self.archive("leaf", version=version, gzip=True, label="duplicate")
            self.refuse(leaf, duplicate)
        self.refuse(leaf, leaf)

    def test_bad_late_input_and_option_errors(self):
        first = self.archive("first")
        last = self.archive("last", gzip=True)
        for options in ((), ("--needed", "--noconfirm"), ("--print", "--noconfirm")):
            with self.subTest(options=options):
                self.refuse(first, last, options=options)
        self.refuse(first, last, op="-Up")
        before = sync.tree(self.root)
        self.call("-Up", first, last, output=f"{first}\n{last}\n")
        self.assertEqual(sync.tree(self.root), before)
        self.lock.write_bytes(b"another transaction")
        self.refuse(first, last)
        self.lock.unlink()
        link = self.incoming / "link"
        link.symlink_to(last)
        for bad in ("", link, self.incoming, self.incoming / "missing"):
            with self.subTest(path=bad):
                self.refuse(first, bad)
        raw = last.read_bytes()
        last.write_bytes(raw[:-3])
        self.refuse(first, last)
        last.write_bytes(raw[:-8] + bytes([raw[-8] ^ 1]) + raw[-7:])
        self.refuse(first, last)
        last.write_bytes(raw)
        self.call("-U", "--noconfirm", first, last,
                  output="installed first 1-1\ninstalled last 1-1\n")

    def test_ownership_and_late_path_conflicts(self):
        one = self.archive("one")
        two = self.archive("two", files=[("bin/one", b"conflicting", 0o755)])
        self.refuse(one, two)
        two = self.archive("two")
        path = self.bin / "two"
        path.write_bytes(b"unowned")
        self.refuse(one, two)
        path.unlink()
        # Another package still owns this path even without the payload.
        sync.local_record(self.local, "owner", "1-1", ["bin/two"])
        self.refuse(one, two)

    def test_payload_cannot_replace_another_input_archive(self):
        src = self.archive("source", gzip=True).rename(self.bin / "target")
        original = src.read_bytes()
        target = self.archive("target")
        self.refuse(src, target)
        self.refuse(target, src)
        self.assertEqual(src.read_bytes(), original)

    def test_late_short_write_unwinds_and_retries(self):
        lib = self.archive("lib")
        cli = self.archive("cli", "lib")
        app = self.archive("app", "cli", files=[("bin/app", b"x"*8192, 0o755)])
        create, delete = sync.IN_CREATE, sync.IN_DELETE
        fd, (db, local, payload) = self.watch((self.lock.parent, create | delete),
                                             (self.local, create | delete),
                                             (self.bin, create | delete | sync.IN_MODIFY))
        # RLIMIT_FSIZE permits both smaller packages and their records. The
        # last payload is short-written and the first two must be rolled back.
        self.call("-U", "--noconfirm", app, lib, cli, reject=True, limit=4096)
        events = self.events(fd, -1)
        self.assertEqual(events[0], (db, create, "db.lck"))
        self.assertEqual(events[-1], (db, delete, "db.lck"))
        self.assertLess(events.index((local, create, "cli-1-1")),
                        events.index((payload, sync.IN_MODIFY, "app")))
        self.assertEqual([e[2] for e in events if e[:2] == (local, delete)], ["cli-1-1", "lib-1-1"])
        self.assertEqual([e[2] for e in events if e[:2] == (payload, delete)], ["app", "cli", "lib"])
        self.call("-U", "--noconfirm", app, lib, cli,
                  output="installed lib 1-1\ninstalled cli 1-1\ninstalled app 1-1\n")
        self.call("-Qqkk")


if __name__ == "__main__":
    unittest.main()
