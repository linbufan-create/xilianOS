# SPDX-License-Identifier: GPL-3.0-only
"""Run the production i386 pacman's installed package search in a private WSL tree."""
import os
import resource
import signal
import subprocess
import unittest

import pacman_check_wsl as check
import pacman_deps_max_wsl as maximum
import pacman_local_query_wsl as local
import pacman_search_wsl as search
import pacman_sync_wsl as sync
from pacman_rollback import snapshot as contents


BAD_DB = "error: cannot read local package database"
CONFLICT = "error: invalid option: conflicting local query flags"
APP = "Print the message of the day"
DATA = "Welcome messages"
RESULTS = f"local/motd 1-1\n    {APP}\nlocal/words 1-1\n    {DATA}\n"


class InstalledSearch(unittest.TestCase):
    # The query helper compares both streams, status and the complete tree
    # (including inode identity and directory ctimes for transient writes).
    setUp = sync.OfflineSync.setUp
    call = sync.OfflineSync.call
    describe = search.RepositoryQueries.describe
    snapshot = search.RepositoryQueries.snapshot
    query = search.RepositoryQueries.query

    def pair(self):
        self.describe("words", DATA, gzip=False)
        self.describe("motd", APP, deps=("words>=1",), files=check.TOOLS)
        self.call("-S", "--noconfirm", "motd",
                  output="installed words 1-1\ninstalled motd 1-1\n")

    def test_locked_local_catalog_without_archives(self):
        self.query("-Qs", fail=True)
        self.query("-Qsq", "motd", fail=True)
        self.pair()
        for path in self.repo.iterdir():
            path.unlink()
        self.repo.rmdir()
        self.lock.write_bytes(b"another transaction")
        self.query("-Qs", output=RESULTS)
        self.query("--query", "--search", "--quiet", output="motd\nwords\n")
        self.query("-Qqs", "MesSaGe", output="motd\nwords\n")
        self.query("--query", "--search", "DAY", "moTD", "print THE",
                   output=f"local/motd 1-1\n    {APP}\n")
        self.query("-Qsq", "WoR", "welcome", "message", output="words\n")
        # Dependencies, files and versions are not searchable fields. A
        # term cannot start in the name and finish in the description.
        for terms in [("words", "print"), ("motd", "welcome"), ("motdPrint",),
                      ("bin/tool",), ("words>=1",), ("1-1",), ("local",)]:
            with self.subTest(terms=terms):
                self.query("-Qs", *terms, fail=True)

    def test_legacy_missing_description_and_bootstrap(self):
        sync.local_record(self.local, "old", "2-1", ["bin/old"])
        staged, desc, _ = check.Fingerprints.bootstrap(self)
        self.binary = staged
        self.lock.write_bytes(b"held")
        self.query("-Qs", output="local/old 2-1\n    None\nlocal/pacman 3.5.4-1\n    None\n")
        self.query("-Qsq", "pacMAN", output="pacman\n")
        self.query("-Qs", "None", fail=True)
        self.query("-Qkk", "pacman", output="pacman: 2 total files, 0 altered files\n")
        # The bootstrap marker still has to follow VERSION directly.
        desc.write_bytes(desc.read_bytes().replace(b"%XOSBOOT%", b"%DESC%\ntext\n\n%XOSBOOT%"))
        self.query("-Qs", "old", error=BAD_DB)

    def test_literal_terms_and_separate_databases(self):
        text = "C++ [abc] 100% %s = {v} #tag"
        self.describe("code", "\t  " + text + " \t")
        self.call("-U", "--noconfirm", self.repo / "code.pkg.tar.gz", output="installed code 1-1\n")
        self.describe("code", "Replacement", version="2-1")
        self.query("-Ssq", "replacement", output="code\n")
        self.query("-Qsq", "replacement", fail=True)
        self.query("-Qs", "c++", "[ABC]", "#TAG", output=f"local/code 1-1\n    {text}\n")
        self.query("-Qsq", "100%", "%s", " = ", "{v}", output="code\n")
        for term in ".*", "^code", "c.de", "[c]", "code$":
            self.query("-Qsq", term, fail=True)
        (self.repo / "code.pkg.tar.gz").write_bytes(b"bad repo")
        self.query("-Qsq", "abc", output="code\n")

    def test_tag_like_text_and_explicit_database(self):
        # Even an entire line resembling a descriptor tag is just text.
        self.describe("example", "%REASON%")
        self.call("-S", "--noconfirm", "example", output="installed example 1-1\n")
        self.query("-Qs", "%reason%", output="local/example 1-1\n    %REASON%\n")
        self.query("-Qeq", output="example\n")
        db = self.root / "other"
        (db / "local").mkdir(parents=True)
        sync.local_record(db / "local", "other", "2-1", [])
        self.query("-Qsq", "--dbpath", db, output="other\n")
        self.query("-Qsq", "-b", db, "example", fail=True)
        self.query("-Qsq", "other", fail=True)

    def test_install_reasons_fingerprints_and_removal(self):
        self.pair()
        app = self.local / "motd-1-1/desc"
        provider = self.local / "words-1-1/desc"
        original = app.read_bytes(), provider.read_bytes()
        self.assertIn(f"%DESC%\n{APP}\n\n%DEPENDS%\nwords>=1\n\n%XOSFILES%\n".encode(), original[0])
        self.assertIn(f"%REASON%\n1\n\n%DESC%\n{DATA}\n\n%XOSFILE%\n".encode(), original[1])
        self.query("-Qi", output=local.info("motd", depends=["words>=1"]) +
                   local.info("words", required=["motd"]))
        for name, flag, label in [("motd", "--asdeps", "installed as dependency"),
                                  ("words", "--asexplicit", "explicitly installed"),
                                  ("motd", "--asexplicit", "explicitly installed"),
                                  ("words", "--asdeps", "installed as dependency")]:
            self.call("-D", "--noconfirm", flag, name,
                      output=f"{name}: install reason has been set to '{label}'\n")
            self.query("-Qs", output=RESULTS)
            self.query("-Qqkk")
        self.assertEqual((app.read_bytes(), provider.read_bytes()), original)
        self.query("-Rsp", "motd", output="motd-1-1\nwords-1-1\n")
        self.call("-Rs", "--noconfirm", "motd", output="removed motd 1-1\nremoved words 1-1\n")
        self.query("-Qs", fail=True)
        self.assertEqual(sync.tree(self.local), {})
        self.assertEqual(sync.tree(self.bin), {})

    def test_named_and_archive_upgrades_replace_and_clear_description(self):
        self.pair()
        self.describe("words", "New greeting", version="2-1", gzip=False)
        self.call("-S", "--noconfirm", "words", output="upgraded words 2-1\n")
        self.query("-Qs", "welcome", fail=True)
        self.query("-Qs", "greeting", output="local/words 2-1\n    New greeting\n")
        archive = sync.OfflineSync.bundle(self, "words", version="3-1")
        self.call("-U", "--noconfirm", archive, output="upgraded words 3-1\n")
        self.assertNotIn(b"%DESC%", (self.local / "words-3-1/desc").read_bytes())
        self.query("-Qs", "words", output="local/words 3-1\n    None\n")
        self.query("-Qsq", "greeting", fail=True)
        self.query("-Qdq", output="words\n")
        self.query("-Qqkk")
        self.call("-R", "--noconfirm", "motd", "words", output="removed motd 1-1\nremoved words 3-1\n")

    def test_short_write_restores_previous_description(self):
        self.pair()
        self.describe("words", "Replacement", version="2-1", gzip=False,
                      files=[("bin/words", b"x" * 8192, 0o644)])

        def limit_file_size():
            signal.signal(signal.SIGXFSZ, signal.SIG_IGN)
            resource.setrlimit(resource.RLIMIT_FSIZE, (4096, 4096))

        before = contents(self.root)
        with (self.local / "words-1-1/desc").open("rb") as desc:
            p = subprocess.run([self.binary, "-S", "-r", self.root, "--config", self.conf,
                                "--noconfirm", "--asexplicit", "words"], cwd=self.root,
                               stdin=subprocess.DEVNULL, capture_output=True, timeout=5,
                               umask=0o022, preexec_fn=limit_file_size)
            self.assertEqual((p.returncode, p.stdout), (1, b""), p)
            self.assertIn(b"failed to commit transaction", p.stderr)
            # Distinguish actual rollback from rejection during preflight.
            self.assertEqual(os.fstat(desc.fileno()).st_nlink, 0)
        self.assertEqual(contents(self.root), before)
        self.query("-Qs", output=RESULTS)
        self.query("-Qdq", output="words\n")
        self.query("-Qqkk")

    def test_full_description_with_maximum_manifest(self):
        version, target = maximum.VERSION, maximum.TARGET
        providers = [maximum.MaximumDependencies.package(self, name) for name in maximum.PROVIDERS]
        self.call("-U", "--noconfirm", *providers, output="".join(
            f"installed {name} {version}\n" for name in maximum.PROVIDERS))
        text = "A" * 126 + "~"
        files = [(f"bin/{target}-00{i}", bytes([i]) * 8192, 0o755) for i in reversed(range(8))]
        self.describe(target, text, version=version, deps=maximum.SPECS, files=files)
        self.call("-S", "--noconfirm", "--asdeps", target, output=f"installed {target} {version}\n")
        self.query("-Qs", text.lower(), output=f"local/{target} {version}\n    {text}\n")
        self.query("-Qdq", output=target + "\n")
        self.query("-Qqkk")
        self.call("-R", "--noconfirm", target, output=f"removed {target} {version}\n")

    def test_validate_unmatched_records_before_output(self):
        sync.local_record(self.local, "alpha", "1-1", [])
        desc = sync.local_record(self.local, "zeta", "1-1", []) / "desc"
        header = desc.read_bytes()
        field = b"%DESC%\nvalid\n\n"
        reason = b"%REASON%\n1\n\n"
        deps = b"%DEPENDS%\nalpha\n\n"
        desc.write_bytes(header + reason + field + deps)
        self.query("-Qsq", "valid", output="zeta\n")
        bad = [b"%DESC%\n" + text + b"\n\n" for text in (
            b"", b"x" * 128, b"x\0y", b"x\ty", b"x\ry", b"x\ny", b"\x1b[1m", b"\x7f", b"\xff")]
        bad += [field + field, deps + field, field + reason, field[:-1], field + b"junk\n"]
        for data in bad:
            with self.subTest(data=data):
                desc.write_bytes(header + data)
                self.query("-Qs", "alpha", error=BAD_DB)
                self.query("-Qsq", error=BAD_DB)

    def test_invalid_terms_and_conflicting_query_modes(self):
        self.pair()
        for term in "", "x" * 128, "\t", "a\nb", "\x1b", "\x7f", b"\x80":
            with self.subTest(term=term):
                self.query("-Qs", "motd", term, error="error: invalid search term")
        for option in "deiklmoptu":
            with self.subTest(option=option):
                self.query("-Qs" + option, "motd", error=CONFLICT)
                self.query("-Q" + option, "--search", "motd", error=CONFLICT)

    def test_missing_or_aliased_record_is_not_a_search_miss(self):
        self.pair()
        path = self.local / "words-1-1/desc"
        local.LocalQueries.reject_record_aliases(self, path, "-Qs", "motd", BAD_DB)

    def test_bad_cache_does_not_publish_a_prefix(self):
        self.pair()
        (self.local / "corrupt").mkdir()
        diagnostic = "error: invalid name for database entry 'corrupt'\n" + BAD_DB
        self.query("-Qs", "motd", error=diagnostic)
        self.query("-Qsq", "absent", error=diagnostic)

    def test_output_failure(self):
        self.pair()
        with open("/dev/full", "wb") as full:
            for op in "-Qs", "-Qsq":
                self.query(op, fail=True, stdout=full)


if __name__ == "__main__":
    unittest.main()
