# SPDX-License-Identifier: GPL-3.0-only
"""Exercise offline -Su and -Sup with the production Linux i386 ELF in WSL."""
from contextlib import ExitStack
import os
import resource
import signal
import subprocess
import unittest

import pacman_multi_remove_wsl as remove
import pacman_multi_sync_wsl as multi
import pacman_print_wsl as preview
import pacman_search_wsl as search
import pacman_sync_wsl as sync
from pacman_rollback import snapshot as contents


class SystemUpgrade(unittest.TestCase):
    setUp = sync.OfflineSync.setUp
    bundle = sync.OfflineSync.bundle
    call = sync.OfflineSync.call
    install = multi.MultiSync.install
    watch = multi.MultiSync.watch
    events = remove.MultiRemove.events
    describe = search.RepositoryQueries.describe
    snapshot = search.RepositoryQueries.snapshot
    query = search.RepositoryQueries.query
    plan = preview.PrintPlan.plan

    def refuse(self):
        # No partial plan, no transient changes to installed files or records.
        self.plan("-Sup", reject=True)
        dirs = [self.bin, self.local, *self.local.iterdir()]
        mask = sync.IN_CREATE | sync.IN_DELETE | sync.IN_MODIFY
        fd, watches = self.watch(*[(folder, mask) for folder in dirs])
        self.call("-Su", "--noconfirm", reject=True)
        self.assertEqual(self.events(fd, watches[0]), [])

    def test_pinned_pair_under_one_lock_with_reasons_and_print_formats(self):
        self.bundle("app", "zlib=1-1")
        self.bundle("zlib", gzip=True)
        self.install("app", output="installed zlib 1-1\ninstalled app 1-1\n")
        app = self.bundle("app", "zlib=2-1", version="2-1")
        lib = self.bundle("zlib", version="2-1", gzip=True)
        unused = self.bundle("extra")
        # Neither upgrade works in isolation. Explicit grouped installs still
        # reject replacements, even if the inputs form a valid upgrade set.
        self.install("app", reject=True)
        self.install("zlib", reject=True)
        self.install("app", "zlib", reject=True)
        self.call("-U", "--noconfirm", app, lib, reject=True)
        self.query("--query", "--upgrades", output="app 1-1 -> 2-1\nzlib 1-1 -> 2-1\n")
        self.lock.write_bytes(b"other writer")
        self.plan("-Sup", output=f"{lib}\n{app}\n")
        self.plan("--sync", "--sysupgrade", "--print", "--print-format=%r/%n:%v:%s",
                  output=f"offline/zlib:2-1:{lib.stat().st_size}\n"
                         f"offline/app:2-1:{app.stat().st_size}\n")
        self.call("-Su", "--noconfirm", reject=True)
        self.lock.unlink()
        with open("/dev/full", "wb") as full:
            self.plan("-Sup", fail=True, stdout=full)

        before = sync.tree(self.repo)
        create, delete = sync.IN_CREATE, sync.IN_DELETE
        opened, closed = 0x20, remove.IN_CLOSE_NOWRITE
        fd, (db, repo, payload) = self.watch((self.lock.parent, create | delete),
                                            (self.repo, opened | closed), (self.bin, create))
        self.call("--sync", "--sysupgrade", "--noconfirm",
                  output="upgraded zlib 2-1\nupgraded app 2-1\n")
        events = self.events(fd, payload)
        self.assertEqual(events[0], (db, create, "db.lck"))
        self.assertCountEqual(events[1:7], [(repo, flag, p.name) for p in (app, lib, unused)
                                             for flag in (opened, closed)])
        self.assertEqual(events[7:], [(payload, create, "zlib"), (payload, create, "app"),
                                      (db, delete, "db.lck")])
        self.assertEqual(sync.tree(self.repo), before)
        self.query("-Qdq", output="zlib\n")
        self.query("-Qeq", output="app\n")
        self.query("-Qqkk")
        self.query("-T", "zlib=2-1", "app=2-1")
        self.query("-Qu", fail=True)

    def test_only_newer_installed_packages_and_empty_success(self):
        self.bundle("absent")
        self.bundle("same", version="1.10-9")
        self.bundle("newer", version="1.10-1")
        self.install("same", "newer", output="installed same 1.10-9\ninstalled newer 1.10-1\n")
        self.bundle("same", version="01.010-009")
        self.bundle("newer", version="1.9-99")
        before = sync.tree(self.root)
        self.plan("-Sup")
        self.call("-Su", "--noconfirm", output=" there is nothing to do\n")
        self.assertEqual(sync.tree(self.root), before)
        self.bundle("same", version="1.10-10")
        self.plan("-Sup", "--print-format", "%n %v", output="same 1.10-10\n")
        self.call("-Su", "--noconfirm", output="upgraded same 1.10-10\n")
        self.query("-Q", output="newer 1.10-1\nsame 1.10-10\n")
        self.query("-Qqkk")

    def test_transitive_order_through_unchanged_provider_and_cycles(self):
        self.bundle("zbase")
        bridge = self.bundle("bridge", "zbase>=1")
        self.bundle("app", "bridge")
        self.bundle("zz")
        self.install("app", "zz", output="installed zbase 1-1\ninstalled bridge 1-1\n"
                     "installed app 1-1\ninstalled zz 1-1\n")
        bridge.unlink()
        before = sync.tree(self.local / "bridge-1-1")
        self.bundle("app", "bridge", version="2-1")
        self.bundle("zz", version="2-1")
        self.bundle("zbase", "app", version="2-1")
        self.refuse()
        self.bundle("zbase", version="2-1")
        # Reconsider the ready set when zbase unblocks bridge, then app.
        self.plan("-Sup", "--print-format=%n", output="zbase\napp\nzz\n")
        self.call("-Su", "--noconfirm",
                  output="upgraded zbase 2-1\nupgraded app 2-1\nupgraded zz 2-1\n")
        self.assertEqual(sync.tree(self.local / "bridge-1-1"), before)
        self.query("-Qqkk")

    def test_new_deps_final_versions_and_reverse_pins(self):
        self.bundle("core")
        self.bundle("editor")
        viewer = self.bundle("viewer", "core=1-1")
        self.install("viewer", "editor", output="installed core 1-1\ninstalled viewer 1-1\n"
                     "installed editor 1-1\n")
        viewer.unlink()
        self.bundle("editor", "plugin", version="2-1")
        self.refuse()
        self.bundle("plugin")
        self.refuse()
        self.bundle("editor", "core=2-1", version="2-1")
        self.bundle("core", version="2-1")
        self.refuse()  # Unchanged viewer still pins core.
        self.bundle("viewer", "core>=2", version="2-1")
        self.bundle("editor", "core<2", version="2-1")
        self.refuse()  # Satisfied by installed core, broken in the new set.
        self.bundle("editor", "core=2-1", version="2-1")
        self.call("-Su", "--noconfirm",
                  output="upgraded core 2-1\nupgraded editor 2-1\nupgraded viewer 2-1\n")
        self.query("-Qqkk")

    def test_path_swaps_duplicate_destinations_and_old_file_damage(self):
        self.bundle("left")
        self.bundle("right")
        self.install("left", "right", output="installed left 1-1\ninstalled right 1-1\n")

        def replace(name, target):
            self.bundle(name, version="2-1", files=[("bin/" + target, b"new", 0o644)])

        replace("left", "right")
        replace("right", "left")
        self.refuse()
        replace("left", "fresh")
        replace("right", "fresh")
        self.refuse()
        replace("right", "renamed")
        unowned = self.bin / "renamed"
        unowned.write_bytes(b"user data")
        self.refuse()
        unowned.unlink()
        old = self.bin / "right"
        data = old.read_bytes()
        old.write_bytes(b"!" + data[1:])
        self.refuse()
        old.write_bytes(data)
        self.call("-Su", "--noconfirm", output="upgraded left 2-1\nupgraded right 2-1\n")
        self.assertEqual({p.name for p in self.bin.iterdir()}, {"fresh", "renamed"})
        self.query("-Qqkk")

    def test_unrelated_bad_metadata_and_corrupt_catalog(self):
        self.bundle("tool")
        self.bundle("other", "tool")
        self.install("other", output="installed tool 1-1\ninstalled other 1-1\n")
        desc = self.local / "tool-1-1/desc"
        raw = desc.read_bytes()
        desc.write_bytes(raw.replace(b"%REASON%\n1", b"%REASON%\n2"))
        self.refuse()  # Corrupt local data also blocks an otherwise empty upgrade.
        self.bundle("other", version="2-1")
        self.refuse()
        desc.write_bytes(raw)
        extra = self.bundle("other", gzip=True)
        self.refuse()
        extra.unlink()
        extra = self.bundle("unrelated", gzip=True)
        raw = extra.read_bytes()
        extra.write_bytes(raw[:-8] + bytes([raw[-8] ^ 1]) + raw[-7:])
        self.refuse()
        extra.write_bytes(raw)
        self.call("-Su", "--noconfirm", output="upgraded other 2-1\n")
        self.query("-Qdq", output="tool\n")
        self.query("-Qqkk")

    def test_invalid_options_do_not_start_a_transaction(self):
        self.bundle("core")
        self.install("core", output="installed core 1-1\n")
        self.bundle("core", version="2-1")
        for args in (("-Su",), ("-Suu", "--noconfirm"), ("-Sup", "--sysupgrade"),
                     ("-Sup", "--noconfirm"), ("-Sup", "core"), ("-Su", "--noconfirm", "core"),
                     ("-Sup", "--print-format=%x"), ("-Sup", "--print-format=%n", "--print-format=%v"),
                     ("-Su", "--noconfirm", "--print-format=%n"), ("-Supq",),
                     ("-Slu", "--noconfirm"), ("-Siu", "--noconfirm"), ("-Ssu", "--noconfirm"),
                     ("-Syu", "--noconfirm"), ("--query", "--sysupgrade"),
                     ("--sync", "--upgrades", "--noconfirm")):
            with self.subTest(args=args):
                self.plan(*args, reject=True)
        for option in "--asdeps", "--asexplicit", "--needed":
            with self.subTest(option=option):
                self.plan("-Su", "--noconfirm", option, reject=True)
                self.plan("-Sup", option, reject=True)

    def test_eight_full_replacements_and_ninth_archive_rejected(self):
        def catalog(version, base):
            for i in range(8):
                files = [(f"bin/p{i}-{j}", bytes([base+8*i+j])*8192, 0o755) for j in range(8)]
                deps = [f"p{i+1}={version}"] if i < 7 else []
                self.bundle(f"p{i}", *deps, version=version, files=files, gzip=bool(i % 2))

        order = list(reversed(range(8)))
        catalog("1-1", 0)
        self.install("p0", output="".join(f"installed p{i} 1-1\n" for i in order))
        catalog("2-1", 64)
        ninth = self.bundle("ninth")
        self.refuse()
        ninth.unlink()
        self.plan("-Sup", "--print-format=%n", output="".join(f"p{i}\n" for i in order))
        self.call("-Su", "--noconfirm", output="".join(f"upgraded p{i} 2-1\n" for i in order))
        self.assertEqual(len(list(self.bin.iterdir())), 64)
        for i in order:
            for j in range(8):
                self.assertEqual((self.bin / f"p{i}-{j}").read_bytes(), bytes([64+8*i+j])*8192)
        self.query("-Qqkk")

    def test_late_payload_short_write(self):
        self.late_short_write(metadata=False)

    def test_late_database_short_write(self):
        self.late_short_write(metadata=True)

    def late_short_write(self, metadata):
        self.describe("core", "Shared engine")
        self.describe("app", "Original tool", deps=("core=1-1",))
        self.install("app", output="installed core 1-1\ninstalled app 1-1\n")
        self.describe("core", "Updated engine", version="2-1",
                      files=[("bin/core", b"updated", 0o755)])
        # In one run only the last payload exceeds the limit. In the
        # other, both payloads fit but the long new description does not.
        limit = 160 if metadata else 4096
        desc = "Replacement tool".ljust(126, "x") if metadata else "Replacement tool"
        payload = b"short" if metadata else b"x" * 8192
        self.describe("app", desc, deps=("core=2-1",), version="2-1",
                      files=[("bin/added", b"new", 0o644), ("bin/app", payload, 0o755)])

        def limit_file_size():
            signal.signal(signal.SIGXFSZ, signal.SIG_IGN)
            resource.setrlimit(resource.RLIMIT_FSIZE, (limit, limit))

        # Track original inodes and the new core record to distinguish
        # rollback from early refusal or a failure in the first package.
        before = contents(self.root)
        create, delete = sync.IN_CREATE, sync.IN_DELETE
        fd, (local,) = self.watch((self.local, create | delete))
        paths = [self.bin / "core", self.bin / "app", self.local / "core-1-1/desc",
                 self.local / "app-1-1/desc"]
        with ExitStack() as stack:
            old = [stack.enter_context(path.open("rb")) for path in paths]
            p = subprocess.run([self.binary, "-Su", "-r", self.root, "--config", self.conf,
                                "--noconfirm"], cwd=self.root, stdin=subprocess.DEVNULL,
                               capture_output=True, timeout=5, umask=0o022, preexec_fn=limit_file_size)
            self.assertEqual((p.returncode, p.stdout), (1, b""), p)
            self.assertIn(b"failed to commit transaction", p.stderr)
            if metadata:
                self.assertIn(b"could not update database", p.stderr)
            for stream in old:
                self.assertEqual(os.fstat(stream.fileno()).st_nlink, 0)
        events = self.events(fd, -1)
        self.assertIn((local, create, "core-2-1"), events)
        self.assertIn((local, delete, "core-2-1"), events)
        for action in (create, delete):
            self.assertEqual((local, action, "app-2-1") in events, metadata)
        self.assertEqual(contents(self.root), before)
        self.query("-Qqkk")
        self.query("-Qdq", output="core\n")
        self.query("-Qsq", "original", output="app\n")
        self.query("-Qu", output="app 1-1 -> 2-1\ncore 1-1 -> 2-1\n")
        self.call("-Su", "--noconfirm", output="upgraded core 2-1\nupgraded app 2-1\n")
        self.query("-Qsq", "replacement", output="app\n")
        if metadata:
            self.assertGreater((self.local / "app-2-1/desc").stat().st_size, limit)
        self.query("-Qqkk")


if __name__ == "__main__":
    unittest.main()
