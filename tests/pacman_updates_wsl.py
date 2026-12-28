# SPDX-License-Identifier: GPL-3.0-only
"""Check read-only local upgrade, foreign and unrequired filters on the i386 ELF."""
import unittest

import pacman_local_query_wsl as local
import pacman_search_wsl as search
import pacman_sync_wsl as sync


APP = "app 1.9-10 -> 1.10-1\n"
CORE = "core 2-9 -> 2-10\n"
FOREIGN = "alone 3-1\nhelper 1-1\n"
LEAVES = "alone 3-1\napp 1.9-10\nnewer 8-1\nsame 5-1\n"
BAD_REPO = "error: cannot read offline repository"


class UpdateFilters(unittest.TestCase):
    # The shared query helper snapshots all data, inode identities and
    # directory change times before each command, including failed queries.
    setUp = sync.OfflineSync.setUp
    snapshot = search.RepositoryQueries.snapshot
    query = search.RepositoryQueries.query
    bundle = sync.OfflineSync.bundle
    record = local.LocalQueries.record

    def catalog(self):
        # Install a real chain, then change the repository. The dependency
        # graph of installed packages must remain independent of new archives.
        self.bundle("core", version="2-9", gzip=True)
        helper = self.bundle("helper")
        self.bundle("app", "core>=2", "helper", version="1.9-10")
        sync.OfflineSync.call(self, "-S", "--noconfirm", "app", output=(
            "installed core 2-9\ninstalled helper 1-1\ninstalled app 1.9-10\n"))
        helper.unlink()
        self.bundle("app", version="1.10-1")
        self.bundle("core", version="2-10", gzip=True)
        self.record("same", version="5-1")
        self.record("newer", version="8-1")
        self.record("alone", version="3-1")
        self.bundle("same", version="5-1")
        self.bundle("newer", version="7-99")
        # Neither similarly named packages nor a misleading archive filename
        # can make an installed package native or eligible for an update.
        self.bundle("alone-tools", "alone", stem="alone", version="9-1")
        self.lock.write_bytes(b"another transaction")

    def test_locked_database_and_long_aliases(self):
        self.catalog()
        self.query("-Qu", output=APP + CORE)
        self.query("--query", "--upgrades", "--quiet", output="app\ncore\n")
        self.query("--query", "--foreign", output=FOREIGN)
        self.query("-Qqm", output="alone\nhelper\n")
        self.query("-Qt", output=LEAVES)
        self.query("--query", "--unrequired", "--quiet", output="alone\napp\nnewer\nsame\n")
        self.query("-Qut", output=APP)
        self.query("--query", "--unrequired", "--upgrades", "--quiet", output="app\n")
        self.query("-Qtm", output="alone 3-1\n")
        self.query("--query", "--foreign", "--quiet", "--unrequired", output="alone\n")

    def test_named_targets_and_misses(self):
        self.catalog()
        self.query("-Qu", "core", "same", "app", "core", output=CORE + APP + CORE)
        self.query("-Qmq", "helper", "app", "alone", "helper", output="helper\nalone\nhelper\n")
        self.query("-Qqt", "same", "core", "alone", "same", output="same\nalone\nsame\n")
        self.query("-Qtqu", "core", "app", "app", output="app\napp\n")
        self.query("-Qmt", "helper", "alone", output="alone 3-1\n")
        for op, args in (("-Qu", ["same", "newer"]), ("-Qm", ["core", "same", "newer"]),
                         ("-Qt", ["helper", "core"]), ("-Qut", ["core"]), ("-Qmt", ["helper"])):
            with self.subTest(op=op):
                self.query(op, *args, fail=True)
        for op, name in (("-Quq", "core"), ("-Qmq", "helper"), ("-Qtq", "app")):
            with self.subTest(op=op):
                self.query(op, name, "alone-tools", name, output=f"{name}\n" * 2,
                           error='error: package "alone-tools" not found')
                self.query(op, "APP", error='error: package "APP" not found')

    def test_numeric_version_and_release_boundaries(self):
        # Compare numeric segments first, then pkgrel only for equal versions.
        self.record("thing", version="1.10-9")
        for version in ("1.9-99", "1.10-8", "1.10-9", "1.010-09"):
            with self.subTest(candidate=version):
                self.bundle("thing", version=version)
                self.query("-Qu", "thing", fail=True)
                self.query("-Qm", fail=True)
        for version in ("1.10-10", "1.11-1", "2-1"):
            with self.subTest(candidate=version):
                self.bundle("thing", version=version)
                self.query("-Qu", output=f"thing 1.10-9 -> {version}\n")

    def test_no_reverse_dependencies_and_cycles(self):
        self.repo.rmdir()
        self.record("alpha", "beta")
        self.record("beta", "alpha")
        self.query("-Qt", fail=True)
        self.record("core", version="1.10-2")
        item = self.record("reader", "core=1.10-1") / "desc"
        self.query("-Qt", output="core 1.10-2\nreader 1-1\n")
        item.write_text(item.read_text().replace("core=1.10-1", "core=1.10"))
        self.query("-Qt", output="reader 1-1\n")
        self.query("-Qt", "core", fail=True)

    def test_empty_unavailable_and_corrupt_repositories(self):
        for op in "-Qu", "-Qm", "-Qt":
            self.query(op, fail=True)
        self.record("solo")
        self.query("-Qm", output="solo 1-1\n")
        self.query("-Qu", fail=True)

        def reject():
            for op in "-Qu", "-Qm", "-Qut", "-Qmt":
                self.query(op, "solo", error=BAD_REPO)
            self.query("-Qt", output="solo 1-1\n")

        self.repo.rmdir()
        reject()
        self.repo.mkdir()
        self.bundle("solo", version="2-1")
        broken = self.bundle("other", gzip=True)
        broken.write_bytes(broken.read_bytes()[:-1])
        reject()
        broken.unlink()
        self.bundle("solo", version="3-1", stem="duplicate")
        reject()

    def test_full_repository_and_empty_result_at_parity(self):
        names = ["unit" + str(i) for i in range(8)]
        for name in reversed(names):
            self.record(name)
            self.bundle(name, version="2-1", gzip=name in names[::2])
        self.query("-Qu", output="".join(f"{name} 1-1 -> 2-1\n" for name in names))
        self.query("-Qm", fail=True)
        self.query("-Qutq", *reversed(names), output="".join(name + "\n" for name in reversed(names)))
        # Even a ninth archive unrelated to the requested target invalidates the scan.
        overflow = self.bundle("overflow")
        for op in "-Qu", "-Qm", "-Qmt":
            self.query(op, names[0], error=BAD_REPO)
        overflow.unlink()
        for name in names:
            self.bundle(name, gzip=name in names[::2])
        self.query("-Qu", fail=True)
        self.query("-Qtq", output="".join(name + "\n" for name in names))

    def test_malformed_database_is_not_a_miss(self):
        self.catalog()
        (self.local / "corrupt").mkdir()
        for op in "-Qu", "-Qm", "-Qt", "-Qut", "-Qmt":
            with self.subTest(op=op):
                self.query(op, "app", error="error: invalid name for database entry 'corrupt'\n"
                           "error: cannot read local package database")

    def test_validate_whole_installed_graph_before_filtering(self):
        self.catalog()
        # This record is neither foreign nor upgradable and is not requested.
        # A damaged graph must still prevent partial leaf results.
        desc = self.local / "same-5-1/desc"
        with desc.open("a", encoding="ascii") as f:
            f.write("%DEPENDS%\napp>\n\n")
        for op in "-Qt", "-Qut", "-Qmt":
            with self.subTest(op=op):
                self.query(op, "app", "alone", error=local.BAD_DESC)
        self.query("-Qu", output=APP + CORE)
        self.query("-Qm", output=FOREIGN)

    def test_conflicts_and_output_errors(self):
        self.catalog()
        conflict = "error: invalid option: conflicting local query flags"
        self.query("-Qum", error=conflict)
        self.query("--query", "--foreign", "--upgrades", "--unrequired", error=conflict)
        for flag in "umt":
            for other in ("i", "l", "k", "kk", "o"):
                with self.subTest(flag=flag, other=other):
                    self.query("-Q" + other + flag, "app", error=conflict)
        with open("/dev/full", "wb") as full:
            for op in "-Qu", "-Qmq", "-Qt":
                self.query(op, fail=True, stdout=full)


if __name__ == "__main__":
    unittest.main()
