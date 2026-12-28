# SPDX-License-Identifier: GPL-3.0-only
"""Exercise recursive removal with the production i386 pacman ELF in private WSL trees."""
import unittest

import pacman_check_wsl as check
import pacman_multi_remove_wsl as remove
import pacman_print_wsl as preview
import pacman_sync_wsl as sync


class RecursiveRemoval(unittest.TestCase):
    setUp = sync.OfflineSync.setUp
    bundle = sync.OfflineSync.bundle
    call = sync.OfflineSync.call
    install = preview.PrintPlan.install
    watch = preview.PrintPlan.watch
    plan = preview.PrintPlan.plan
    snapshot = preview.PrintPlan.snapshot
    query = preview.PrintPlan.query
    events = remove.MultiRemove.events

    def pair(self):
        self.bundle("core")
        self.bundle("app", "core")
        self.install("app", output="installed core 1-1\ninstalled app 1-1\n")

    def refuse(self, *names):
        # The preview helper watches for transient writes, including locks.
        # The writer may lock the database, but cannot start deleting members
        # or records and then silently restore them after a preflight failure.
        self.plan("-Rsp", *names, reject=True)
        folders = (self.bin, self.local, *self.local.iterdir())
        fd, watches = self.watch(*[(folder, sync.IN_DELETE) for folder in folders])
        self.call("-Rs", "--noconfirm", *names, reject=True)
        self.assertEqual(self.events(fd, watches[0]), [])

    def test_transitive_closure_is_local_and_only_follows_requested_roots(self):
        self.bundle("orphan")
        self.install("--asdeps", "orphan", output="installed orphan 1-1\n")
        original = sync.tree(self.local), sync.tree(self.bin)
        core = self.bundle("core", version="1.10-2", gzip=True,
                           files=[("bin/data", b"abc", 0o644), ("bin/extra", b"x"*2048, 0o755)])
        self.bundle("middle", "core>=1.9")
        # core is initially also needed by middle. Reconsider it once
        # middle joins the set, and never emit the repeated provider twice.
        self.bundle("viewer", "core=1.10", "middle")
        self.install("viewer", output="installed core 1.10-2\ninstalled middle 1-1\n"
                     "installed viewer 1-1\n")
        core.write_bytes(b"offline catalog must not be scanned")
        self.query("-Qdtq", output="orphan\n")
        self.plan("-Rp", "viewer", output="viewer-1-1\n")
        self.plan("-Rsp", "viewer", output="viewer-1-1\nmiddle-1-1\ncore-1.10-2\n")
        self.plan("--remove", "--recursive", "--print", "--print-format=%r/%n %v %s", "viewer",
                  output="local/viewer 1-1 10\nlocal/middle 1-1 10\nlocal/core 1.10-2 2051\n")
        self.call("--remove", "--recursive", "--noconfirm", "viewer",
                  output="removed viewer 1-1\nremoved middle 1-1\nremoved core 1.10-2\n")
        self.assertEqual((sync.tree(self.local), sync.tree(self.bin)), original)
        self.query("-Qqkk")

    def test_external_consumer_keeps_shared_subtree_until_both_roots_are_named(self):
        self.bundle("core")
        self.bundle("codec", "core")
        self.bundle("reader", "codec>=1")
        self.bundle("writer", "codec=1")
        self.install("reader", "writer", output="installed core 1-1\ninstalled codec 1-1\n"
                     "installed reader 1-1\ninstalled writer 1-1\n")
        self.plan("-Rsp", "reader", output="reader-1-1\n")
        self.refuse("codec")
        self.refuse("reader", "codec")
        self.refuse("writer", "core")
        self.call("-Rs", "--noconfirm", "reader", output="removed reader 1-1\n")
        self.query("-Qdq", output="codec\ncore\n")
        self.query("-Qdt", fail=True)
        self.install("reader", output="installed reader 1-1\n")
        # Preserve argument order for independent consumers. The shared
        # provider and its dependency must each be added just once.
        order = ["writer", "reader", "codec", "core"]
        self.plan("-Rps", "--print-format=%n", "writer", "reader",
                  output="".join(name + "\n" for name in order))
        create, delete = sync.IN_CREATE, sync.IN_DELETE
        fd, (db, records, payload) = self.watch((self.lock.parent, create | delete),
                                                (self.local, delete), (self.bin, delete))
        self.call("-Rs", "--noconfirm", "writer", "reader",
                  output="".join(f"removed {name} 1-1\n" for name in order))
        events = self.events(fd, payload)
        self.assertEqual((events[0], events[-1]), ((db, create, "db.lck"), (db, delete, "db.lck")))
        self.assertEqual([e for e in events if e[0] == db], [events[0], events[-1]])
        self.assertEqual([name for wd, _, name in events if wd == records],
                         [f"{name}-1-1" for name in order])
        self.assertEqual([name for wd, _, name in events if wd == payload], order)
        self.assertEqual(sync.tree(self.local), {})
        self.assertEqual(sync.tree(self.bin), {})

    def test_explicit_boundary_and_later_database_changes(self):
        self.bundle("core")
        self.bundle("codec", "core")
        self.bundle("player", "codec")
        self.install("player", "codec", output="installed core 1-1\ninstalled codec 1-1\n"
                     "installed player 1-1\n")
        self.query("-Qeq", output="codec\nplayer\n")
        self.plan("-Rsp", "player", output="player-1-1\n")
        # An explicit package can still be removed by naming it. An
        # earlier argument that is blocked by player must wait for it.
        self.plan("-Rsp", "codec", "player", output="player-1-1\ncodec-1-1\ncore-1-1\n")
        self.call("-D", "--asdeps", "--noconfirm", "codec",
                  output="codec: install reason has been set to 'installed as dependency'\n")
        self.plan("-Rsp", "player", output="player-1-1\ncodec-1-1\ncore-1-1\n")
        self.call("-D", "--asexplicit", "--noconfirm", "core",
                  output="core: install reason has been set to 'explicitly installed'\n")
        self.plan("-Rsp", "player", output="player-1-1\ncodec-1-1\n")
        self.call("-Rs", "--noconfirm", "player", output="removed player 1-1\nremoved codec 1-1\n")
        self.query("-Qe", output="core 1-1\n")
        self.query("-Qqkk")

    def test_same_name_with_unsatisfied_version_is_not_an_edge(self):
        self.pair()
        # A local record can have a broken requirement. The same-name
        # orphan does not satisfy it and must not be swept into the group.
        desc = self.local / "app-1-1" / "desc"
        before = desc.read_bytes()
        self.assertIn(b"%DEPENDS%\ncore\n\n", before)
        desc.write_bytes(before.replace(b"%DEPENDS%\ncore\n", b"%DEPENDS%\ncore>=2\n"))
        self.query("-Qdtq", output="core\n")
        self.plan("-Rsp", "app", output="app-1-1\n")
        self.call("-Rs", "--noconfirm", "app", output="removed app 1-1\n")
        self.query("-Qdq", output="core\n")
        self.query("-Qqkk")

    def test_ninth_discovered_member_rejects_instead_of_truncating(self):
        # Install from paths so the eight-package repo limit cannot reject
        # the setup or mask an error in the removal limit.
        for i in range(9):
            deps = [f"p{i-1}"] if i else []
            path = self.bundle(f"p{i}", *deps)
            self.call("-U", "--asdeps", "--noconfirm", path, output=f"installed p{i} 1-1\n")
        self.refuse("p8")
        self.refuse("p8", "p0")
        self.refuse(*(f"p{i}" for i in range(9)))
        self.query("-Qdtq", output="p8\n")
        self.query("-Qqkk")
        self.call("-R", "--noconfirm", "p8", output="removed p8 1-1\n")
        self.plan("-Rsp", "p7", output="".join(f"p{i}-1-1\n" for i in reversed(range(8))))
        self.call("-Rs", "--noconfirm", "p7",
                  output="".join(f"removed p{i} 1-1\n" for i in reversed(range(8))))
        self.assertEqual(sync.tree(self.local), {})
        self.assertEqual(sync.tree(self.bin), {})

    def test_held_lock_and_output_errors_leave_no_side_effects(self):
        self.pair()
        self.lock.write_bytes(b"existing writer")
        before = self.snapshot()
        self.plan("-Rsp", "app", output="app-1-1\ncore-1-1\n")
        with open("/dev/full", "wb") as full:
            self.plan("-Rsp", "--print-format=%n", "app", fail=True, stdout=full)
        self.call("-Rs", "--noconfirm", "app", reject=True)
        self.assertEqual(self.snapshot(), before)
        self.lock.unlink()
        (self.bin / ".pm-mode").write_bytes(b"reserved")
        self.plan("-Rsp", "app", output="app-1-1\ncore-1-1\n")
        self.call("-Rs", "--noconfirm", "app", reject=True)
        self.query("-Qqkk")

    def test_damage_in_implicit_member_blocks_entire_operation(self):
        self.pair()
        record = self.local / "core-1-1"
        desc = record / "desc"
        original = desc.read_bytes()
        self.assertIn(b"%REASON%\n1\n\n", original)
        for path, data in [(desc, original.replace(b"%REASON%\n1", b"%REASON%\n2")),
                           (desc, original[:-1]), (record / "files", b"%FILES%\n\n"),
                           (self.bin / "core", b"core 2-1")]:
            with self.subTest(path=path, data=data):
                previous = path.read_bytes()
                path.write_bytes(data)
                self.refuse("app")
                path.write_bytes(previous)
        extra = record / "extra"
        extra.write_bytes(b"preserve")
        self.refuse("app")
        extra.unlink()
        # A loop includes the requested package. No row may be printed
        # before the resulting removal order has been validated.
        desc.write_bytes(original.replace(b"%XOSFILE%", b"%DEPENDS%\napp\n\n%XOSFILE%"))
        self.query("-Qqkk")
        self.refuse("app")
        desc.write_bytes(original)
        self.plan("-Rsp", "app", output="app-1-1\ncore-1-1\n")
        self.query("-Qqkk")

    def test_reserved_bootstrap_is_not_a_recursive_target(self):
        check.Fingerprints.bootstrap(self)
        self.bundle("helper", "pacman>=3.5")
        self.install("helper", output="installed helper 1-1\n")
        self.refuse("pacman")
        self.refuse("helper", "pacman")
        self.plan("-Rsp", "helper", output="helper-1-1\n")
        self.call("-Rs", "--noconfirm", "helper", output="removed helper 1-1\n")
        self.query("-Qe", output="pacman 3.5.4-1\n")
        self.query("-Qqkk")

    def test_invalid_flags_names_and_distinct_sync_search(self):
        self.pair()
        for names in [(), ("app", "app"), ("missing",), ("app", "missing"),
                      ("app", "core=1"), ("../app",), ("",), ("x"*24,)]:
            with self.subTest(names=names):
                self.refuse(*names)
        for args in [("-Rs",), ("--remove", "--recursive"), ("-Rss", "--noconfirm"),
                     ("-Rssp",), ("-Rs", "--recursive", "--noconfirm"),
                     ("--remove", "--recursive", "--recursive", "--print"),
                     ("-R", "--search", "--noconfirm"), ("-S", "--recursive"),
                     ("-Rs", "--noconfirm", "--print"), ("-Rs", "--print-format=%n"),
                     ("-Rs", "--noconfirm", "--print-format=%n"),
                     ("-Rsp", "--print-format=%x"), ("-Rs", "--noconfirm", "--asdeps"),
                     ("-Rs", "--noconfirm", "--asexplicit"), ("-Rsp", "--needed"),
                     ("-Rs", "--cascade", "--noconfirm"), ("-Rs", "--unneeded", "--noconfirm"),
                     ("-Rs", "--nosave", "--noconfirm"), ("-Rs", "--nodeps", "--noconfirm"),
                     ("-Q", "--recursive"), ("-U", "--recursive", "--noconfirm")]:
            with self.subTest(args=args):
                self.plan(*args, "app", reject=True)
        self.plan("-Ss", "app", output="offline/app 1-1 [installed]\n    None\n")
        self.plan("--sync", "--search", "--quiet", "app", output="app\n")
        self.query("-Qqkk")


if __name__ == "__main__":
    unittest.main()
