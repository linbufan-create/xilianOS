# SPDX-License-Identifier: GPL-3.0-only
"""Exercise read-only -Qp with the production i386 pacman ELF in private WSL trees."""
import os
import unittest

import pacman_multi_sync_wsl as multi
import pacman_search_wsl as search
import pacman_sync_wsl as sync


# Archive queries omit the repository field. Expected metadata comes from
# the hand-written offline catalog fixtures, not another pacman invocation.
APP = search.APP_INFO.split("\n", 1)[1]
DATA = search.DATA_INFO.split("\n", 1)[1]


class ArchiveQueries(unittest.TestCase):
    setUp = sync.OfflineSync.setUp
    bundle = sync.OfflineSync.bundle
    describe = search.RepositoryQueries.describe
    snapshot = search.RepositoryQueries.snapshot
    query = search.RepositoryQueries.query
    watch = multi.MultiSync.watch

    def archives(self):
        search.RepositoryQueries.catalog(self)
        return self.repo / "z.pkg.tar.gz", self.repo / "b.pkg.tar"

    def test_summary_and_lists_ignore_locked_database(self):
        app, data = self.archives()
        # The installed data package is older. Neither it nor a broken
        # neighboring archive should affect direct file queries.
        (self.repo / "bad.pkg.tar").write_bytes(b"bad")
        (self.local / "broken").mkdir()
        self.query("-Qp", data, app, data, output="motd-data 1.10-2\nmotd 1.0-1\nmotd-data 1.10-2\n")
        self.query("--query", "--file", "--quiet", app, data, output="motd\nmotd-data\n")
        self.query("-Qpq", app, app, output="motd\nmotd\n")
        # The tar stores motd before greet. The public file list is sorted.
        paths = f"motd {self.bin}/greet\nmotd {self.bin}/motd\n"
        self.query("-Qpl", app, data, output=paths + f"motd-data {self.bin}/motd-data\n")
        self.query("-Qplq", app, output=f"{self.bin}/greet\n{self.bin}/motd\n")
        self.query("--query", "--file", "--info", "--list", app, output=APP + paths)
        self.query("-Qpi", data, app, output=DATA + APP)

    def test_file_paths_and_no_transient_lock(self):
        # The file need not be in repo/, end in a tar suffix or match pkgname.
        path = self.bundle("tool").rename(self.root / "-local archive")
        events, _ = self.watch((self.lock.parent, sync.IN_CREATE | sync.IN_DELETE))
        self.query("-Qp", "--", path.name, output="tool 1-1\n")
        self.query("-Qpi", path, output="Name           : tool\nVersion        : 1-1\n"
                   "Depends On     : None\nInstalled Size : 8 bytes\n"
                   "Architecture   : i386\nDescription    : None\n\n")
        self.query("-Qp", "tool", error="error: cannot load package archive: tool")
        with self.assertRaises(BlockingIOError):
            os.read(events, 4096)

    def test_repeated_info_lifetimes_and_maximum_payload(self):
        # Each target has its own lifetime, unlike a transaction that must
        # retain the entire batch. In particular a reused package pointer
        # must not find the previous archive's metadata in the loader.
        app, data = self.archives()
        self.query("-Qpi", *([app, data] * 16), output=(APP + DATA) * 16)
        files = [(f"bin/f{i}", bytes([i]) * 8192, 0o755) for i in reversed(range(8))]
        full = self.bundle("full", "lib>=1", files=files, gzip=True)
        info = ("Name           : full\nVersion        : 1-1\nDepends On     : lib>=1\n"
                "Installed Size : 65536 bytes\nArchitecture   : i386\nDescription    : None\n\n")
        listing = "".join(f"full {self.bin}/f{i}\n" for i in range(8))
        self.query("-Qpil", *([full] * 16), output=(info + listing) * 16)

    def test_bad_archive_does_not_reuse_previous_or_skip_next(self):
        app, data = self.archives()
        link = self.root / "link"
        link.symlink_to(app)
        corrupt = self.root / "bad"
        raw = bytearray(app.read_bytes())
        raw[-8] ^= 1  # CRC mismatch in a complete gzip member.
        corrupt.write_bytes(raw)
        for bad in ("", self.root / "absent", self.repo, link, corrupt):
            with self.subTest(path=bad):
                self.query("-Qpi", app, bad, data, output=APP + DATA,
                           error=f"error: cannot load package archive: {bad}")
        corrupt.write_bytes(data.read_bytes()[:-1])
        self.query("-Qp", corrupt, data, corrupt, output="motd-data 1.10-2\n",
                   error="\n".join([f"error: cannot load package archive: {corrupt}"] * 2))

    def test_no_targets_and_conflicting_options(self):
        archive = self.bundle("demo")
        for op in "-Qp", "-Qpi", "-Qplq":
            self.query(op, error="error: no targets specified (use -h for help)")
        for op in "-Qpk", "-Qpkk", "-Qplk", "-Qpo", "-Qpm", "-Qpt", "-Qpu", "-Qpiq", "-Qpii":
            with self.subTest(option=op):
                self.query(op, archive, error="error: invalid option: conflicting local query flags")

    def test_file_option_is_query_only(self):
        # -p has a different meaning in upstream transaction commands.
        # Even with confirmation supplied an unsupported option must never
        # trigger a write. Use valid candidates and a real installed target.
        archive = self.bundle("fresh")
        old = self.bundle("old")
        sync.OfflineSync.call(self, "-U", "--noconfirm", old, output="installed old 1-1\n")
        for op, target in (("-S", "fresh"), ("-U", archive), ("-R", "old")):
            with self.subTest(operation=op):
                self.query(op + "p", "--noconfirm", target, error="error: invalid option")
                self.query(op, "--noconfirm", "--file", target, error="error: invalid option")
                sync.OfflineSync.call(self, op, "--noconfirm", "--print", target, reject=True)
        self.query("-Q", output="old 1-1\n")

    def test_failed_output_is_not_success(self):
        app, data = self.archives()
        with open("/dev/full", "wb") as full:
            for op in "-Qp", "-Qpq", "-Qpl", "-Qpi", "-Qpil":
                with self.subTest(option=op):
                    self.query(op, app, data, fail=True, stdout=full)


if __name__ == "__main__":
    unittest.main()
