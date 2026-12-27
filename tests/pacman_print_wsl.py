# SPDX-License-Identifier: GPL-3.0-only
"""Run the production Linux i386 ELF's offline -Sp plans in private WSL trees."""
import os
import unittest

import pacman_multi_sync_wsl as multi
import pacman_search_wsl as search
import pacman_sync_wsl as sync


class PrintPlan(unittest.TestCase):
    setUp = sync.OfflineSync.setUp
    bundle = sync.OfflineSync.bundle
    call = sync.OfflineSync.call
    install = multi.MultiSync.install
    watch = multi.MultiSync.watch
    snapshot = search.RepositoryQueries.snapshot
    query = search.RepositoryQueries.query

    def plan(self, *args, reject=False, **kwargs):
        # Watch both the lock directory and installed records. A transient
        # db.lck or mode probe could otherwise vanish before the snapshot.
        dirs = [self.root, self.lock.parent, self.local, self.bin, self.repo, *self.local.iterdir()]
        attrib, close_write, moved_from, moved_to = 4, 8, 0x40, 0x80
        mask = (sync.IN_CREATE | sync.IN_DELETE | sync.IN_MODIFY |
                attrib | close_write | moved_from | moved_to)
        fd, _ = self.watch(*[(folder, mask) for folder in dirs])
        if reject:
            before = self.snapshot()
            self.call(*args, reject=True)
            self.assertEqual(self.snapshot(), before)
        else:
            self.query(*args, **kwargs)
        with self.assertRaises(BlockingIOError):
            os.read(fd, 65536)

    def test_dependency_order_paths_and_existing_lock(self):
        # Directory order, archive basenames and requested names disagree.
        writer = self.bundle("writer", "tools", stem="a")
        editor = self.bundle("editor", "core=1.10", "tools", gzip=True, stem="z")
        tools = self.bundle("tools", "core>=1.9")
        core = self.bundle("core", version="1.10-2", gzip=True)
        self.bundle("unused")
        names = "writer", "editor", "tools"
        files = f"{core}\n{tools}\n{writer}\n{editor}\n"
        self.plan("-Sp", *names, output=files)
        self.lock.write_text("owned by another process")
        self.plan("--sync", "--print", *names, output=files)
        self.plan("-Sp", *names, "absent", error="error: target not found: absent")
        self.lock.unlink()
        self.install(*names, output="installed core 1.10-2\ninstalled tools 1-1\n"
                     "installed writer 1-1\ninstalled editor 1-1\n")
        self.query("-Qqkk")

    def test_eight_targets_and_ninth_rejected_without_partial_output(self):
        names = [f"app{i}" for i in range(8)]
        paths = [self.bundle(names[0])]
        for i in range(1, len(names)):
            paths.append(self.bundle(names[i], names[i-1], gzip=bool(i % 2)))
        self.lock.write_bytes(b"another writer")
        self.plan("-Sp", *reversed(names), output="".join(f"{path}\n" for path in paths))
        self.plan("-Sp", *names, "extra", reject=True)
        self.plan("-Sp", *names[:-1], names[0], reject=True)
        self.bundle("extra")
        self.plan("-Sp", *names, reject=True)

    def test_existing_lock_survives_database_version_failure(self):
        self.bundle("fresh")
        self.lock.write_bytes(b"another writer")
        # A depends file makes the upstream local backend report version 1.
        # This rejects the NOLOCK transaction *during* alpm_trans_init.
        old = self.local / "old-1"
        old.mkdir()
        (old / "depends").write_bytes(b"")
        self.plan("-Sp", "fresh", reject=True)
        self.assertEqual(self.lock.read_bytes(), b"another writer")
        self.lock.unlink()
        self.plan("-Sp", "fresh", reject=True)

    def test_archive_bytes_and_literal_percent(self):
        raw = self.bundle("base", version="3-2", stem="files")
        zipped = self.bundle("app", "base", gzip=True, stem="app2",
                             files=[("bin/app", b"A"*8192, 0o755)])
        # %s is the archive length, distinct from its unpacked file size.
        self.plan("-Sp", "--print-format", "%n %v %s %l", "app",
                  output=f"base 3-2 {raw.stat().st_size} {raw}\n"
                         f"app 1-1 {zipped.stat().st_size} {zipped}\n")
        self.plan("--sync", "--print", "--print-format=%%n:%r/%n@%v%%", "app",
                  output="%n:offline/base@3-2%\n%n:offline/app@1-1%\n")
        fmt = "x"*125 + "%n"
        self.plan("-Sp", "--print-format", fmt, "base", output="x"*125 + "base\n")

        # A percent token inside an expanded path is literal input, even if
        # another field follows it. Use a second private root for this case.
        self.root = self.root / "path %s-%r-%n-%%"
        self.bin = self.root / "bin"
        self.local = self.root / "db/local"
        self.lock = self.root / "db/db.lck"
        self.repo = self.root / "repo"
        for folder in self.bin, self.local, self.repo:
            folder.mkdir(parents=True)
        file = self.bundle("app")
        self.plan("-Sp", "--print-format=%l %s", "app", output=f"{file} {file.stat().st_size}\n")

    def test_no_partial_output_when_late_preflight_fails(self):
        self.bundle("core")
        self.bundle("editor", "core")
        self.bundle("late", "other")
        self.bundle("other", "late")
        for target in ("editor", "missing", "late", "../core"):
            with self.subTest(target=target):
                self.plan("-Sp", "editor", target, reject=True)
        self.bundle("late", "core>=2")
        self.plan("-Sp", "editor", "late", reject=True)
        self.bundle("late", files=[("bin/editor", b"collision", 0o755)])
        self.plan("-Sp", "editor", "late", reject=True)
        self.bundle("late")
        (self.bin / "late").write_bytes(b"unmanaged")
        self.plan("-Sp", "editor", "late", reject=True)
        damaged = self.bundle("extra", gzip=True)
        damaged.write_bytes(damaged.read_bytes()[:-2])
        self.plan("-Sp", "editor", reject=True)

    def test_skips_equivalent_versions_and_shows_only_new_work(self):
        self.bundle("base", version="1.10-1")
        app = self.bundle("reader", "base>=1.9")
        self.install("base", output="installed base 1.10-1\n")
        self.bundle("base", version="01.010-001")
        self.plan("-Sp", "--needed", "base")
        self.plan("-Sp", "--needed", "base", "reader", output=f"{app}\n")
        self.plan("-Sp", "reader", output=f"{app}\n")
        self.plan("-Sp", "--needed", "base", "reader", "absent", reject=True)
        self.plan("-Sp", "base", "reader", reject=True)
        self.install("reader", output="installed reader 1-1\n")
        self.plan("-Sp", "--needed", "base", "reader")
        self.query("-Qqkk")

    def test_upgrade_checks_reverse_dependencies_and_old_files(self):
        self.bundle("core", version="1.9-3")
        self.bundle("reader", "core<2")
        self.install("reader", output="installed core 1.9-3\ninstalled reader 1-1\n")
        for version in ("1.8-9", "2-1"):
            self.bundle("core", version=version)
            self.plan("-Sp", "core", reject=True)
        new = self.bundle("core", version="1.10-1")
        self.plan("-Sp", "--needed", "--print-format=%n-%v", "core", output="core-1.10-1\n")
        self.plan("-Sp", "core", output=f"{new}\n")
        self.plan("-Sp", "--needed", "core", "reader", reject=True)
        self.query("-Qu", output="core 1.9-3 -> 1.10-1\n")
        path = self.bin / "core"
        original = path.read_bytes()
        for data in (original[:-1] + b"4", b"modified"):
            with self.subTest(data=data):
                path.write_bytes(data)
                self.plan("-Sp", "core", reject=True)
        path.write_bytes(original)
        self.plan("-Sp", "core", output=f"{new}\n")
        (self.local / "core-1.9-3" / "unmanaged").write_bytes(b"preserve")
        self.plan("-Sp", "core", reject=True)

    def test_invalid_formats_and_unsupported_combinations(self):
        fresh = self.bundle("fresh")
        self.bundle("old")
        self.install("old", output="installed old 1-1\n")
        for fmt in ("", "%", "%x", "%n%", "%n %10s", "%n\n%l", "\x7f", "\u00e9", "x"*128):
            with self.subTest(fmt=fmt):
                self.plan("-Sp", "--print-format", fmt, "fresh", reject=True)
        for args in (("-Sp",), ("-Spq", "fresh"), ("-Slp",), ("-Sip", "fresh"),
                     ("-Ssp", "fresh"), ("-S", "--file", "fresh"),
                     ("-S", "--print-format=%n", "fresh"), ("-Q", "--print", fresh),
                     ("-Sp", "--print-format=%n", "--print-format=%v", "fresh"),
                     ("-Qp", "--print-format=%n", fresh), ("-Rp", "old"), ("-Up", fresh),
                     ("-Sp", "--noconfirm", "fresh"), ("-S", "--noconfirm", "--print", "fresh"),
                     ("-S", "--noconfirm", "--print-format=%n", "fresh")):
            with self.subTest(args=args):
                self.plan(*args, reject=True)

    def test_failed_output_is_not_success(self):
        self.bundle("app")
        with open("/dev/full", "wb") as full:
            self.plan("-Sp", "app", fail=True, stdout=full)
            self.plan("-Sp", "--print-format=%n", "app", fail=True, stdout=full)


if __name__ == "__main__":
    unittest.main()
