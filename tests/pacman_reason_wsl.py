# SPDX-License-Identifier: GPL-3.0-only
"""Check pacman install reasons and orphan filters with the production i386 ELF."""
import os
import resource
import signal
import subprocess
import unittest

import pacman_deps_max_wsl as maximum
import pacman_local_query_wsl as local
import pacman_multi_sync_wsl as multi
import pacman_search_wsl as search
import pacman_sync_wsl as sync
from pacman_rollback import snapshot as contents


CONFLICT = "error: invalid option: conflicting local query flags"


class InstallReasons(unittest.TestCase):
    # Each query checks both streams, status and the whole private tree,
    # including directory change times for transient lock or staging writes.
    setUp = sync.OfflineSync.setUp
    bundle = sync.OfflineSync.bundle
    call = sync.OfflineSync.call
    install = multi.MultiSync.install
    record = local.LocalQueries.record
    snapshot = search.RepositoryQueries.snapshot
    query = search.RepositoryQueries.query

    def reason(self, name, dependency, version="1-1"):
        # Upstream 3.5.4 writes REASON only for dependencies. Check the
        # actual record, independently of the query reader's interpretation.
        data = (self.local / f"{name}-{version}" / "desc").read_bytes()
        self.assertEqual(data.count(b"%REASON%"), int(dependency), data)
        if dependency:
            prefix = f"%NAME%\n{name}\n\n%VERSION%\n{version}\n\n%REASON%\n1\n\n"
            self.assertTrue(data.startswith(prefix.encode("ascii")), data)

    def test_empty_and_legacy_local_records(self):
        for op in "-Qe", "-Qd", "-Qdt", "-Qet":
            self.query(op, fail=True)
        self.record("pacman", version="3.5.4-1", files=["bin/pacman", "pm.conf"])
        self.record("app", "core>=1")
        self.record("core")
        self.repo.rmdir()
        self.lock.write_bytes(b"another transaction")
        self.query("--query", "--explicit", output="app 1-1\ncore 1-1\npacman 3.5.4-1\n")
        self.query("-Qetq", output="app\npacman\n")
        self.query("--query", "--deps", fail=True)
        self.query("-Qdt", fail=True)

    def test_sync_records_and_locked_named_queries(self):
        self.bundle("core", version="1.10-2", gzip=True)
        self.bundle("tool", "core>=1.9")
        self.bundle("app", "tool")
        self.bundle("docs")
        self.install("app", "docs", output="installed core 1.10-2\ninstalled tool 1-1\n"
                     "installed app 1-1\ninstalled docs 1-1\n")
        self.reason("core", True, "1.10-2")
        self.reason("tool", True)
        self.reason("app", False)
        self.reason("docs", False)
        self.lock.write_bytes(b"foreign lock")
        (self.repo / "bad.pkg.tar").write_bytes(b"local queries must not load this")
        self.query("-Qe", output="app 1-1\ndocs 1-1\n")
        self.query("--query", "--deps", output="core 1.10-2\ntool 1-1\n")
        self.query("-Qqd", "tool", "app", "core", "tool", output="tool\ncore\ntool\n")
        self.query("--query", "--explicit", "--quiet", "docs", "core", "app", output="docs\napp\n")
        self.query("-Qe", "tool", "core", fail=True)
        self.query("-Qd", "app", "docs", fail=True)
        self.query("-Qdq", "core", "absent", "app", "tool", output="core\ntool\n",
                   error='error: package "absent" not found')
        self.query("-Qqkk")

    def test_late_explicit_target_overrides_resolution_order(self):
        self.bundle("core")
        self.bundle("lib", "core")
        self.bundle("reader", "lib")
        self.bundle("writer", "lib")
        # A shared provider discovered while resolving reader can be named
        # later in the command. A provider named first stays explicit too.
        for names in [("reader", "writer", "lib"), ("lib", "reader", "writer")]:
            with self.subTest(names=names):
                self.install(*names, output="installed core 1-1\ninstalled lib 1-1\n"
                             "installed reader 1-1\ninstalled writer 1-1\n")
                self.reason("lib", False)
                self.reason("core", True)
                self.query("-Qeq", output="lib\nreader\nwriter\n")
                self.query("-Qdq", output="core\n")
                self.query("-Qteq", output="reader\nwriter\n")
                self.query("-Qdt", fail=True)
                self.call("-R", "--noconfirm", "reader", "writer", "lib", "core",
                          output="removed reader 1-1\nremoved writer 1-1\n"
                                 "removed lib 1-1\nremoved core 1-1\n")

    def test_foreign_and_upgrade_intersections(self):
        self.bundle("core")
        helper = self.bundle("helper")
        docs = self.bundle("docs")
        self.bundle("app", "core", "helper")
        self.install("app", "docs", output="installed core 1-1\ninstalled helper 1-1\n"
                     "installed app 1-1\ninstalled docs 1-1\n")
        helper.unlink()
        docs.unlink()
        self.bundle("core", version="2-1")
        self.bundle("app", version="1-2")
        self.query("-Qeu", output="app 1-1 -> 1-2\n")
        self.query("--query", "--deps", "--upgrades", "core", "app", "core",
                   output="core 1-1 -> 2-1\n"*2)
        self.query("-Quteq", output="app\n")
        self.query("-Qdut", fail=True)
        self.query("--query", "--foreign", "--explicit", "--quiet", output="docs\n")
        self.query("-Qmd", output="helper 1-1\n")
        self.query("-Qmdt", fail=True)
        self.query("-Qemt", output="docs 1-1\n")
        self.call("-R", "--noconfirm", "app", output="removed app 1-1\n")
        self.query("-Qmdtq", output="helper\n")
        self.query("-Qdtqu", output="core\n")
        self.query("-Qeu", fail=True)

    def test_archive_install_marks_all_supplied_inputs_explicit(self):
        core = self.bundle("core")
        app = self.bundle("app", "core", gzip=True)
        extra = self.bundle("extra", "core")
        self.call("-U", "--noconfirm", app, core,
                  output="installed core 1-1\ninstalled app 1-1\n")
        self.call("-U", "--noconfirm", extra, output="installed extra 1-1\n")
        for name in ("core", "app", "extra"):
            self.reason(name, False)
        self.query("-Qeq", output="app\ncore\nextra\n")
        self.query("-Qd", fail=True)
        self.query("-Qet", output="app 1-1\nextra 1-1\n")
        self.call("-R", "--noconfirm", "app", "extra",
                  output="removed app 1-1\nremoved extra 1-1\n")
        self.query("-Qdt", fail=True)
        self.query("-Qet", output="core 1-1\n")

    def test_orphans_after_last_consumer_is_removed(self):
        self.bundle("core")
        self.bundle("lib", "core")
        self.bundle("reader", "lib")
        self.bundle("writer", "lib")
        self.install("reader", output="installed core 1-1\ninstalled lib 1-1\n"
                     "installed reader 1-1\n")
        self.install("writer", output="installed writer 1-1\n")
        self.query("-Qdt", fail=True)
        self.call("-R", "--noconfirm", "writer", output="removed writer 1-1\n")
        self.query("-Qdt", fail=True)
        self.call("-R", "--noconfirm", "reader", output="removed reader 1-1\n")
        self.query("-Qdt", output="lib 1-1\n")
        self.query("--query", "--deps", "--unrequired", "--quiet", output="lib\n")
        self.query("-Qdq", output="core\nlib\n")
        self.query("-Qe", fail=True)
        self.call("-R", "--noconfirm", "lib", output="removed lib 1-1\n")
        self.query("-Qtdq", output="core\n")
        self.query("-Qqkk")

    def test_needed_does_not_promote_an_installed_dependency(self):
        self.bundle("core", version="1.10-1")
        self.bundle("reader", "core>=1.9")
        self.bundle("writer", "core")
        self.install("reader", output="installed core 1.10-1\ninstalled reader 1-1\n")
        self.reason("core", True, "1.10-1")
        warning = "warning: core-1.10-1 is up to date -- skipping\n"
        before = sync.tree(self.root)
        self.install("--needed", "core", output=warning + " there is nothing to do\n")
        self.assertEqual(sync.tree(self.root), before)
        self.bundle("core", version="01.010-001")
        previous = sync.tree(self.local / "core-1.10-1")
        self.install("--needed", "writer", "core", output=warning + "installed writer 1-1\n")
        self.assertEqual(sync.tree(self.local / "core-1.10-1"), previous)
        self.query("-Qd", output="core 1.10-1\n")
        self.query("-Qeq", output="reader\nwriter\n")

    def test_both_upgrade_paths_keep_the_original_reason(self):
        self.bundle("core")
        self.bundle("app", "core")
        self.install("app", output="installed core 1-1\ninstalled app 1-1\n")
        for op, version in [("-S", "2-1"), ("-U", "3-1")]:
            for name, deps in [("core", ()), ("app", ("core",))]:
                with self.subTest(op=op, name=name):
                    path = self.bundle(name, *deps, version=version)
                    self.call(op, "--noconfirm", path if op == "-U" else name,
                              output=f"upgraded {name} {version}\n")
                    self.reason(name, name == "core", version)
            self.query("-Qe", output=f"app {version}\n")
            self.query("-Qd", output=f"core {version}\n")
            self.query("-Qdt", fail=True)
            self.query("-Qqkk")

    def test_dependency_reason_with_full_payload_and_manifest(self):
        # Leave room in the offline catalog by supplying the eight
        # providers explicitly. The implicit middle layer needs all
        # eight dependency fields and all eight 8 KiB file records.
        make = maximum.MaximumDependencies.package
        version, target = maximum.VERSION, maximum.TARGET
        providers = [make(self, name) for name in maximum.PROVIDERS]
        self.call("-U", "--noconfirm", *providers, output="".join(
            f"installed {name} {version}\n" for name in maximum.PROVIDERS))
        path = make(self, target, maximum.SPECS, 8)
        path.rename(self.repo / path.name)
        self.bundle("app", target)
        self.install("app", output=f"installed {target} {version}\ninstalled app 1-1\n")
        self.reason(target, True, version)
        self.query("-Qd", output=f"{target} {version}\n")
        self.query("-Qqkk")
        self.call("-R", "--noconfirm", target, "app",
                  output=f"removed app 1-1\nremoved {target} {version}\n")
        self.query("-Qd", fail=True)

    def test_short_write_restores_dependency_reason(self):
        self.bundle("lib")
        self.bundle("app", "lib")
        self.install("app", output="installed lib 1-1\ninstalled app 1-1\n")
        self.bundle("lib", version="2-1", files=[("bin/lib", b"x"*8192, 0o755)])

        def limit_file_size():
            signal.signal(signal.SIGXFSZ, signal.SIG_IGN)
            resource.setrlimit(resource.RLIMIT_FSIZE, (4096, 4096))

        # Prove the old record was unlinked and restored, so a preflight
        # refusal cannot pass the rollback check by leaving it untouched.
        before = contents(self.root)
        with (self.local / "lib-1-1/desc").open("rb") as desc:
            p = subprocess.run([self.binary, "-S", "-r", self.root, "--config", self.conf,
                                "--noconfirm", "lib"], cwd=self.root, stdin=subprocess.DEVNULL,
                               capture_output=True, timeout=5, umask=0o022,
                               preexec_fn=limit_file_size)
            self.assertEqual((p.returncode, p.stdout), (1, b""), p)
            self.assertIn(b"failed to commit transaction", p.stderr)
            self.assertEqual(os.fstat(desc.fileno()).st_nlink, 0)
        self.assertEqual(contents(self.root), before)
        self.reason("lib", True)
        self.query("-Qd", output="lib 1-1\n")
        self.query("-Qqkk")

    def test_validate_all_reasons_before_printing_even_a_named_match(self):
        self.bundle("core")
        self.bundle("app", "core")
        self.install("app", output="installed core 1-1\ninstalled app 1-1\n")
        # Manually supply a minimal record so the expected grammar is
        # independent of the transaction writer. It sorts after both matches.
        desc = self.record("zulu", "core") / "desc"
        head, deps = desc.read_bytes().split(b"%DEPENDS%")
        deps = b"%DEPENDS%" + deps
        reason = b"%REASON%\n1\n\n"
        desc.write_bytes(head + reason + deps)
        self.query("-Qdq", output="core\nzulu\n")
        self.query("-Qdt", output="zulu 1-1\n")
        self.lock.write_bytes(b"foreign lock")
        malformed = [head + b"%REASON%\n" + value + b"\n\n" + deps
                     for value in (b"0", b"2", b"", b"01", b"1\n1", b"1\0x")]
        malformed.extend((head + reason*2 + deps, head + deps + reason,
                          head.replace(b"%VERSION%", reason + b"%VERSION%") + deps,
                          head + reason[:-1] + deps, head + reason + b"%DEPENDS%\ncore>\n\n"))
        for data in malformed:
            desc.write_bytes(data)
            for op, name in (("-Qe", "app"), ("-Qd", "core")):
                with self.subTest(data=data, op=op):
                    self.query(op, name, error=local.BAD_DESC)
        desc.write_bytes(head + deps)
        self.query("-Qeq", output="app\nzulu\n")
        self.query("-Qd", output="core 1-1\n")

    def test_corrupt_reason_blocks_unlocked_removal_and_upgrade(self):
        self.bundle("core")
        self.bundle("app", "core")
        self.install("app", output="installed core 1-1\ninstalled app 1-1\n")
        self.call("-R", "--noconfirm", "app", output="removed app 1-1\n")
        update = self.bundle("core", version="2-1")
        desc = self.local / "core-1-1" / "desc"
        original = desc.read_bytes()
        self.reason("core", True)
        desc.write_bytes(original.replace(b"%REASON%\n1", b"%REASON%\n2"))
        before = contents(self.root)
        for op, target in (("-R", "core"), ("-U", update), ("-S", "core")):
            with self.subTest(op=op):
                self.assertFalse(self.lock.exists())
                self.call(op, "--noconfirm", target,
                          error="failed to prepare transaction (could not open database)")
                self.assertFalse(self.lock.exists())
                self.assertEqual(contents(self.root), before)
        # The same targets work once just the damaged record is restored.
        desc.write_bytes(original)
        self.call("-U", "--noconfirm", update, output="upgraded core 2-1\n")
        self.reason("core", True, "2-1")
        self.call("-R", "--noconfirm", "core", output="removed core 2-1\n")

    def test_conflicting_flags_and_output_errors(self):
        self.bundle("core")
        app = self.bundle("app", "core")
        self.install("app", output="installed core 1-1\ninstalled app 1-1\n")
        for flag in "ed":
            for other in ("p", "i", "l", "k", "kk", "o", "um"):
                with self.subTest(flag=flag, other=other):
                    self.query("-Q" + other + flag, app if other == "p" else "app", error=CONFLICT)
        self.query("-Qde", error=CONFLICT)
        self.query("-Qed", error=CONFLICT)
        self.query("--query", "--explicit", "--deps", error=CONFLICT)
        with open("/dev/full", "wb") as full:
            for op in "-Qe", "-Qdq", "-Qet":
                self.query(op, fail=True, stdout=full)


if __name__ == "__main__":
    unittest.main()
