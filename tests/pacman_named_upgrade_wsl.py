# SPDX-License-Identifier: GPL-3.0-only
"""Check explicit repository upgrades with the production Linux i386 ELF in WSL."""
import os
import resource
import signal
import stat
import subprocess
import unittest

import pacman_search_wsl as search
import pacman_sync_wsl as sync
import pacman_sysupgrade_wsl as system
from pacman_rollback import snapshot as contents
from pacman_upgrade_wsl import NEW, OLD


class NamedUpgrades(unittest.TestCase):
    # The sync helper checks every rejected preflight for unchanged inodes,
    # mtimes, modes, links and contents throughout this private /tmp tree.
    setUp = sync.OfflineSync.setUp
    bundle = sync.OfflineSync.bundle
    call = sync.OfflineSync.call
    sync = sync.OfflineSync.sync
    snapshot = search.RepositoryQueries.snapshot
    query = search.RepositoryQueries.query
    describe = search.RepositoryQueries.describe
    plan = system.SystemUpgrade.plan
    watch = system.SystemUpgrade.watch
    events = system.SystemUpgrade.events
    check_single_scan = system.SystemUpgrade.check_single_scan

    def refuse_upgrade(self, name):
        # Check that the commit never started, even if rollback could
        # hide a transient installation or removal from the final snapshot.
        self.plan("-Sp", name, reject=True)
        dirs = [self.bin, self.local, *self.local.iterdir()]
        mask = sync.IN_CREATE | sync.IN_DELETE | sync.IN_MODIFY
        fd, watches = self.watch(*[(directory, mask) for directory in dirs])
        self.sync(name, reject=True)
        self.assertEqual(self.events(fd, watches[0]), [])

    def test_metadata_selects_target_and_changes_file_set(self):
        self.bundle("kit", version="1.9-9", files=OLD, stem="misleading", gzip=True)
        self.sync("kit", "installed kit 1.9-9\n")
        self.bundle("kit", version="1.10-1", files=NEW, stem="misleading", gzip=True)
        self.bundle("kit-tools", version="9-1", stem="kit")
        repo = sync.tree(self.repo)
        self.query("-Qu", output="kit 1.9-9 -> 1.10-1\n")
        self.call("--sync", "--noconfirm", "kit", output="upgraded kit 1.10-1\n")
        self.assertEqual(sync.tree(self.repo), repo)
        self.assertEqual(list(self.local.iterdir()), [self.local / "kit-1.10-1"])
        self.assertEqual(set(self.bin.iterdir()), {self.root / name for name, _, _ in NEW})
        for name, data, mode in NEW:
            path = self.root / name
            self.assertEqual(path.read_bytes(), data)
            self.assertEqual(stat.S_IMODE(path.stat().st_mode), mode)
        self.query("-Qqkk", "kit")
        self.query("-Qu", fail=True)
        self.call("-R", "--noconfirm", "kit", output="removed kit 1.10-1\n")
        self.assertFalse(list(self.bin.iterdir()) or list(self.local.iterdir()))

    def test_needed_skips_equal_without_rewriting(self):
        action = ("--sync", "--needed", "--noconfirm", "kit")
        self.bundle("kit", version="1.9-2")
        self.call(*action, output="installed kit 1.9-2\n")
        self.bundle("kit", version="1.10-1")
        self.call(*action, output="upgraded kit 1.10-1\n")
        for equivalent in ("1.10-1", "01.010-001"):
            # Compare version semantics, not the file name or package bytes.
            self.bundle("kit", version=equivalent, files=NEW)
            before = sync.tree(self.root)
            self.call(*action, output="warning: kit-1.10-1 is up to date -- skipping\n"
                      " there is nothing to do\n")
            self.assertEqual(sync.tree(self.root), before)
        self.bundle("kit", version="1.9-3")
        self.call(*action, reject=True)
        self.bundle("kit", version="1.10-1")
        self.lock.write_text("other")
        self.call(*action, reject=True)
        self.lock.unlink()
        (self.repo / "bad.pkg.tar").write_bytes(b"invalid")
        self.call(*action, reject=True)

    def test_needed_requires_an_explicit_sync_write(self):
        archive = self.bundle("kit")
        for args in (("-Sl",), ("-Ss", "kit"), ("-Si", "kit"), ("-Q", "kit"),
                     ("-S", "kit"), ("-U", "--noconfirm", archive),
                     ("-R", "--noconfirm", "kit"), ("-S", "--noconfirm", "kit", "lib")):
            with self.subTest(args=args):
                self.call(args[0], "--needed", *args[1:], reject=True)

    def test_only_strictly_newer(self):
        self.bundle("kit", version="1.10-9")
        self.sync("kit", "installed kit 1.10-9\n")
        self.sync("kit", error="already installed: kit")
        for candidate in ("01.010-009", "1.9-99", "1.10-8"):
            with self.subTest(candidate=candidate):
                self.bundle("kit", version=candidate)
                self.sync("kit", reject=True)
        self.bundle("kit", version="1.10-10")
        self.sync("kit", "upgraded kit 1.10-10\n")
        self.assertEqual((self.bin / "kit").read_bytes(), b"kit 1.10-10")

    def test_installed_provider_upgrade_must_be_explicit(self):
        self.bundle("core")
        self.bundle("app", "core")
        self.sync("app", "installed core 1-1\ninstalled app 1-1\n")
        self.bundle("app", "core>=2", "helper", version="2-1")
        self.bundle("core", version="2-1")
        helper = self.bundle("helper")
        self.sync("app", reject=True)
        self.query("-Quq", output="app\ncore\n")
        self.sync("core", "upgraded core 2-1\n")
        helper.unlink()
        self.sync("app", reject=True)
        self.bundle("helper")
        self.sync("helper", "installed helper 1-1\n")
        self.sync("app", "upgraded app 2-1\n")
        self.query("-Q", output="app 2-1\ncore 2-1\nhelper 1-1\n")
        self.call("-R", "--noconfirm", "helper", reject=True)
        self.query("-Qqkk")

    def test_one_replacement_pulls_shared_transitive_dependencies_in_one_scan(self):
        self.bundle("core")
        self.sync("core", "installed core 1-1\n")
        self.bundle("editor", "core", stem="a")
        self.sync("editor", "installed editor 1-1\n")
        before = sync.tree(self.local / "core-1-1")
        self.bundle("core", version="2-1")
        self.bundle("unrelated", "missing")
        app = self.bundle("editor", "plugin", "codec>=1.9", version="2-1", stem="a")
        plugin = self.bundle("plugin", "codec=1.10", gzip=True, stem="b")
        codec = self.bundle("codec", "core=1-1", version="1.10-2", stem="z")
        # Local archive transactions never look in the offline directory.
        self.plan("-Up", app, reject=True)
        self.call("-U", "--noconfirm", app, reject=True)
        self.call("-U", "--noconfirm", app, plugin, codec, reject=True)
        for names in (("plugin", "editor"), ("editor", "plugin")):
            self.plan("-Sp", "--needed", *names, reject=True)
            self.call("-S", "--needed", "--noconfirm", *names, reject=True)
        self.lock.write_bytes(b"held")
        self.plan("-Sp", "editor", output=f"{codec}\n{plugin}\n{app}\n")
        self.plan("--sync", "--print", "--needed", "--print-format=%r/%n-%v", "editor",
                  output="offline/codec-1.10-2\noffline/plugin-1-1\noffline/editor-2-1\n")
        self.sync("editor", reject=True)
        self.assertEqual(self.lock.read_bytes(), b"held")
        self.lock.unlink()
        self.check_single_scan("-S", "--noconfirm", "--needed", "editor",
                               order=("codec", "plugin", "editor"),
                               output="installed codec 1.10-2\ninstalled plugin 1-1\n"
                                      "upgraded editor 2-1\n")
        self.assertEqual(sync.tree(self.local / "core-1-1"), before)
        self.query("-Qu", output="core 1-1 -> 2-1\n")
        self.query("-Qdq", output="codec\nplugin\n")
        self.query("-Qeq", output="core\neditor\n")
        self.query("-Qqkk")
        self.call("-Rs", "--noconfirm", "editor", output="removed editor 2-1\n"
                  "removed plugin 1-1\nremoved codec 1.10-2\n")
        self.query("-Q", output="core 1-1\n")

    def test_reason_overrides_and_needed_skip_only_affect_changed_packages(self):
        self.bundle("core")
        self.sync("core", "installed core 1-1\n")
        self.bundle("tool")
        self.sync("tool", "installed tool 1-1\n")
        self.bundle("tool", "first", version="2-1")
        self.bundle("first", "core")
        self.call("-S", "--noconfirm", "--asdeps", "tool",
                  output="installed first 1-1\nupgraded tool 2-1\n")
        self.query("-Qdq", output="first\ntool\n")
        self.query("-Qeq", output="core\n")
        self.bundle("second", "first")
        # A different archive of the same version must neither pull the
        # new requirement nor promote the package when skipped.
        self.bundle("tool", "second", version="02-01")
        before = sync.tree(self.root)
        self.plan("-Sp", "--needed", "tool")
        self.call("-S", "--noconfirm", "--needed", "--asexplicit", "tool",
                  output="warning: tool-2-1 is up to date -- skipping\n there is nothing to do\n")
        self.assertEqual(sync.tree(self.root), before)
        self.bundle("tool", "second", version="3-1")
        self.call("-S", "--noconfirm", "--asexplicit", "tool",
                  output="installed second 1-1\nupgraded tool 3-1\n")
        self.query("-Qeq", output="core\nsecond\ntool\n")
        self.query("-Qdq", output="first\n")
        self.query("-Qqkk")

    def test_missing_indirect_provider_incompatible_version_and_cycles(self):
        self.bundle("core")
        self.bundle("app", "core")
        self.sync("app", "installed core 1-1\ninstalled app 1-1\n")
        self.bundle("app", "plugin", version="2-1")
        self.bundle("plugin", "codec")
        self.refuse_upgrade("app")
        self.bundle("core", version="2-1")
        for requirement in ("core>=2", "plugin", "app=1-1", "app=2-1"):
            with self.subTest(requirement=requirement):
                self.bundle("codec", requirement)
                self.refuse_upgrade("app")
        self.bundle("codec", "core")
        self.sync("app", "installed codec 1-1\ninstalled plugin 1-1\nupgraded app 2-1\n")
        self.query("-Q", output="app 2-1\ncodec 1-1\ncore 1-1\nplugin 1-1\n")
        self.query("-Qqkk")

    def test_unchanged_consumer_blocks_fresh_chain_and_keeps_its_reason(self):
        self.bundle("engine")
        self.bundle("viewer", "engine=1-1")
        self.sync("viewer", "installed engine 1-1\ninstalled viewer 1-1\n")
        self.bundle("engine", "plugin", version="2-1")
        self.bundle("plugin", "data")
        self.bundle("data")
        self.refuse_upgrade("engine")
        self.bundle("viewer", "engine>=1", version="2-1")
        self.refuse_upgrade("engine")  # The installed viewer still pins 1-1.
        self.sync("viewer", "upgraded viewer 2-1\n")
        self.bundle("plugin", "viewer")
        self.refuse_upgrade("engine")  # Cycle through the unchanged consumer.
        self.bundle("plugin", "data")
        self.sync("engine", "installed data 1-1\ninstalled plugin 1-1\nupgraded engine 2-1\n")
        self.query("-Qdq", output="data\nengine\nplugin\n")
        self.query("-Qeq", output="viewer\n")
        self.query("-Qqkk")

    def test_fresh_paths_cannot_take_released_owned_or_unmanaged_files(self):
        self.bundle("kit", files=OLD)
        self.sync("kit", "installed kit 1-1\n")
        self.bundle("kit", "plugin", version="2-1", files=NEW)
        self.bundle("plugin", "data")
        (self.bin / "unmanaged").write_bytes(b"other")
        for name in ("obsolete", "added", "plugin", "unmanaged"):
            with self.subTest(name=name):
                self.bundle("data", files=[("bin/" + name, b"new", 0o644)])
                self.refuse_upgrade("kit")
        self.bundle("data")
        path = self.bin / "tool"
        original = path.read_bytes()
        path.write_bytes(b"!" + original[1:])
        self.refuse_upgrade("kit")
        path.write_bytes(original)
        self.sync("kit", "installed data 1-1\ninstalled plugin 1-1\nupgraded kit 2-1\n")
        self.assertEqual((self.bin / "unmanaged").read_bytes(), b"other")
        self.query("-Qqkk")

    def test_reverse_pin_and_cycle(self):
        self.bundle("core")
        self.bundle("shell", "core=1-1")
        self.sync("shell", "installed core 1-1\ninstalled shell 1-1\n")
        self.bundle("core", version="2-1")
        self.sync("core", reject=True)
        self.bundle("shell", "core>=1", version="2-1")
        self.sync("shell", "upgraded shell 2-1\n")
        self.bundle("core", "shell", version="2-1")
        self.sync("core", reject=True)
        self.bundle("core", version="2-1")
        self.sync("core", "upgraded core 2-1\n")
        self.query("-Qqkk")

    def test_complete_repository_and_exclusive_lock(self):
        self.bundle("app")
        self.sync("app", "installed app 1-1\n")
        self.bundle("app", version="2-1")
        corrupt = self.repo / "z.pkg.tar"
        corrupt.write_bytes(b"invalid unrelated archive")
        self.sync("app", error="cannot read offline repository")
        corrupt.unlink()
        duplicate = self.bundle("app", version="3-1", gzip=True)
        self.sync("app", error="cannot read offline repository")
        duplicate.unlink()
        self.lock.write_bytes(b"held by another client")
        self.sync("app", reject=True)
        self.lock.unlink()
        self.call("-S", "app", reject=True)
        self.call("-S", "--noconfirm", "app", "app", reject=True)
        self.sync("app", "upgraded app 2-1\n")

    def test_changed_old_member_and_unowned_destination(self):
        self.bundle("kit", files=OLD)
        self.sync("kit", "installed kit 1-1\n")
        self.bundle("kit", version="2-1", files=NEW)
        path = self.bin / "obsolete"
        original = path.read_bytes()
        path.write_bytes(b"!" + original[1:])
        self.sync("kit", reject=True)
        path.write_bytes(original)
        collision = self.bin / "added"
        collision.write_bytes(b"not owned by kit")
        self.sync("kit", reject=True)
        collision.unlink()
        self.sync("kit", "upgraded kit 2-1\n")

    def test_late_short_write_restores_previous_payload_and_database(self):
        self.late_short_write()

    def test_fresh_dependencies_rolled_back_after_replacement_payload_failure(self):
        self.late_short_write(mixed=True)

    def test_fresh_dependencies_rolled_back_after_replacement_database_failure(self):
        self.late_short_write(mixed=True, metadata=True)

    def late_short_write(self, mixed=False, metadata=False):
        self.bundle("kit", files=OLD)
        self.sync("kit", "installed kit 1-1\n")
        deps, flags = (), []
        if mixed:
            self.bundle("base")
            self.bundle("plugin", "base")
            deps, flags = ("plugin",), ["--asdeps"]
        if metadata:
            # Every payload and old record fits, but not the new desc.
            limit = 190
            self.describe("kit", "Replacement".ljust(126, "x"), version="2-1", deps=deps,
                          files=[(name, data[:64], mode) for name, data, mode in NEW], gzip=False)
        else:
            # Only the last replacement file (bin/tool) exceeds this child limit.
            limit = 4096
            self.bundle("kit", *deps, version="2-1", files=NEW)
            self.assertEqual([name for name, data, _ in NEW if len(data) > limit], ["bin/tool"])

        def limit_file_size():
            signal.signal(signal.SIGXFSZ, signal.SIG_IGN)
            resource.setrlimit(resource.RLIMIT_FSIZE, (limit, limit))

        before = contents(self.root)
        create, delete = sync.IN_CREATE, sync.IN_DELETE
        fd, (local,) = self.watch((self.local, create | delete))
        # Open descriptors retain the original inodes across unlink. Check
        # both link counts to distinguish rollback from preflight refusal.
        with (self.bin / "tool").open("rb") as old, (self.local / "kit-1-1/desc").open("rb") as desc:
            p = subprocess.run([self.binary, "-S", "-r", self.root, "--config", self.conf,
                                "--noconfirm", *flags, "kit"], cwd=self.root, stdin=subprocess.DEVNULL,
                               capture_output=True, timeout=5, umask=0o022, preexec_fn=limit_file_size)
            self.assertEqual((p.returncode, p.stdout), (1, b""), p)
            self.assertIn(b"failed to commit transaction", p.stderr)
            if metadata:
                self.assertIn(b"could not update database", p.stderr)
            for f in old, desc:
                self.assertEqual(os.fstat(f.fileno()).st_nlink, 0)
        events = self.events(fd, -1)
        if mixed:
            names = ["base-1-1", "plugin-1-1"]
            self.assertEqual([(a, n) for wd, a, n in events if wd == local and n in names],
                             [(create, n) for n in names] + [(delete, n) for n in reversed(names)])
        for action in (create, delete):
            self.assertEqual((local, action, "kit-2-1") in events, metadata)
        self.assertEqual(contents(self.root), before)
        self.query("-Qqkk")
        self.query("-Qeq", output="kit\n")
        self.query("-Qu", output="kit 1-1 -> 2-1\n")
        if mixed:
            self.call("-S", "--noconfirm", *flags, "kit", output="installed base 1-1\n"
                      "installed plugin 1-1\nupgraded kit 2-1\n")
            self.query("-Qdq", output="base\nkit\nplugin\n")
        else:
            self.sync("kit", "upgraded kit 2-1\n")
        if metadata:
            self.assertGreater((self.local / "kit-2-1/desc").stat().st_size, limit)
        self.query("-Qqkk")


if __name__ == "__main__":
    unittest.main()
