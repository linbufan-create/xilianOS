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

    def test_providers_must_be_installed_explicitly(self):
        self.bundle("core")
        self.bundle("app", "core")
        self.sync("app", "installed core 1-1\ninstalled app 1-1\n")
        self.bundle("app", "core>=2", "helper", version="2-1")
        self.bundle("core", version="2-1")
        self.bundle("helper")
        self.sync("app", reject=True)
        self.query("-Quq", output="app\ncore\n")
        self.sync("core", "upgraded core 2-1\n")
        self.sync("app", reject=True)
        self.sync("helper", "installed helper 1-1\n")
        self.sync("app", "upgraded app 2-1\n")
        self.query("-Q", output="app 2-1\ncore 2-1\nhelper 1-1\n")
        self.call("-R", "--noconfirm", "helper", reject=True)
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
        self.bundle("kit", files=OLD)
        self.sync("kit", "installed kit 1-1\n")
        # Only the last replacement file (bin/tool) exceeds this child limit.
        self.bundle("kit", version="2-1", files=NEW)
        self.assertEqual([name for name, data, _ in NEW if len(data) > 4096], ["bin/tool"])

        def limit_file_size():
            signal.signal(signal.SIGXFSZ, signal.SIG_IGN)
            resource.setrlimit(resource.RLIMIT_FSIZE, (4096, 4096))

        before = contents(self.root)
        # Open descriptors retain the original inodes across unlink. Check
        # both link counts to distinguish rollback from preflight refusal.
        with (self.bin / "tool").open("rb") as old, (self.local / "kit-1-1/desc").open("rb") as desc:
            p = subprocess.run([self.binary, "-S", "-r", self.root, "--config", self.conf,
                                "--noconfirm", "kit"], cwd=self.root, stdin=subprocess.DEVNULL,
                               capture_output=True, timeout=5, umask=0o022, preexec_fn=limit_file_size)
            self.assertEqual((p.returncode, p.stdout), (1, b""), p)
            self.assertIn(b"failed to commit transaction", p.stderr)
            for f in old, desc:
                self.assertEqual(os.fstat(f.fileno()).st_nlink, 0)
        self.assertEqual(contents(self.root), before)
        self.query("-Qqkk")
        self.query("-Qu", output="kit 1-1 -> 2-1\n")
        self.sync("kit", "upgraded kit 2-1\n")
        self.query("-Qqkk")


if __name__ == "__main__":
    unittest.main()
