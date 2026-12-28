# SPDX-License-Identifier: GPL-3.0-only
"""Exercise pacman --asdeps and --asexplicit using the production i386 ELF in WSL."""
import os
import resource
import signal
import subprocess
import unittest

import pacman_print_wsl as preview
import pacman_reason_wsl as reasons
import pacman_sync_wsl as sync
from pacman_rollback import snapshot as contents


FLAGS = ("--asdeps", "--asexplicit")


class ReasonFlags(unittest.TestCase):
    setUp = reasons.InstallReasons.setUp
    bundle = reasons.InstallReasons.bundle
    call = reasons.InstallReasons.call
    install = reasons.InstallReasons.install
    query = reasons.InstallReasons.query
    snapshot = reasons.InstallReasons.snapshot
    reason = reasons.InstallReasons.reason
    watch = preview.PrintPlan.watch
    plan = preview.PrintPlan.plan

    def test_sync_overrides_named_and_automatic_packages(self):
        self.bundle("core", gzip=True)
        self.bundle("lib", "core")
        self.bundle("reader", "lib")
        self.bundle("writer", "lib")
        for flag in FLAGS:
            with self.subTest(flag=flag):
                # core is pulled in automatically. The provider lib is
                # discovered before it appears as a command line target.
                self.install(flag, "reader", "lib", "writer",
                             output="installed core 1-1\ninstalled lib 1-1\n"
                                    "installed reader 1-1\ninstalled writer 1-1\n")
                for name in ("core", "lib", "reader", "writer"):
                    self.reason(name, flag == "--asdeps")
                selected, other = ("d", "e") if flag == "--asdeps" else ("e", "d")
                self.query("-Qq" + selected, output="core\nlib\nreader\nwriter\n")
                self.query("-Qqt" + selected, output="reader\nwriter\n")
                self.query("-Q" + other, fail=True)
                self.query("-Qqkk")
                self.call("-R", "--noconfirm", "core", "reader", "writer", "lib",
                          output="removed reader 1-1\nremoved writer 1-1\n"
                                 "removed lib 1-1\nremoved core 1-1\n")

    def test_grouped_archives_and_reused_providers(self):
        core = self.bundle("core")
        app = self.bundle("app", "core", gzip=True)
        self.call("--upgrade", "--asdeps", "--noconfirm", app, core,
                  output="installed core 1-1\ninstalled app 1-1\n")
        self.query("-Qdtq", output="app\n")
        before = sync.tree(self.local / "core-1-1")
        helper = self.bundle("helper", "core")
        extra = self.bundle("extra", "helper")
        self.call("-U", "--noconfirm", "--asexplicit", extra, helper,
                  output="installed helper 1-1\ninstalled extra 1-1\n")
        self.bundle("tool", "core")
        self.install("--asexplicit", "tool", output="installed tool 1-1\n")
        self.assertEqual(sync.tree(self.local / "core-1-1"), before)
        self.query("-Qdq", output="app\ncore\n")
        self.query("-Qeq", output="extra\nhelper\ntool\n")
        self.query("-Qqkk")

    def test_needed_skips_without_changing_reasons(self):
        self.bundle("core", version="1.10-1")
        self.bundle("app", "core")
        self.install("app", output="installed core 1.10-1\ninstalled app 1-1\n")
        self.bundle("core", version="01.010-001")
        for name, version, flag in (("core", "1.10-1", "--asexplicit"), ("app", "1-1", "--asdeps")):
            with self.subTest(name=name, flag=flag):
                warning = f"warning: {name}-{version} is up to date -- skipping\n"
                before = sync.tree(self.root)
                self.install("--needed", flag, name, output=warning + " there is nothing to do\n")
                self.assertEqual(sync.tree(self.root), before)
                # Mix a skipped target with actual new work. The override
                # applies only to the package that gets installed.
                new = "extra-" + name
                self.bundle(new, name)
                old = self.local / f"{name}-{version}"
                previous = sync.tree(old)
                self.install(flag, "--needed", new, name, output=warning + f"installed {new} 1-1\n")
                self.assertEqual(sync.tree(old), previous)
                self.reason(new, flag == "--asdeps")
        self.query("-Qdq", output="core\nextra-app\n")
        self.query("-Qeq", output="app\nextra-core\n")

    def test_both_upgrade_paths_override_then_inherit(self):
        self.bundle("kit")
        self.install("kit", output="installed kit 1-1\n")
        # Each flagged replacement must reverse the previous reason.
        for op, first in (("-S", 2), ("-U", 5)):
            for offset, flag in enumerate(("--asdeps", None, "--asexplicit")):
                with self.subTest(op=op, flag=flag):
                    version = f"{first + offset}-1"
                    archive = self.bundle("kit", version=version)
                    args = [flag] if flag else []
                    self.call(op, "--noconfirm", *args, archive if op == "-U" else "kit",
                              output=f"upgraded kit {version}\n")
                    self.reason("kit", flag != "--asexplicit", version)
                    self.query("-Qet" if flag == "--asexplicit" else "-Qdt",
                               output=f"kit {version}\n")
                    self.query("-Qqkk")

    def test_preview_never_rewrites_or_locks(self):
        core = self.bundle("core")
        app = self.bundle("app", "core", gzip=True)
        for flag in FLAGS:
            self.plan("-Sp", flag, "app", output=f"{core}\n{app}\n")
            self.plan("-Up", flag, "--print-format=%n", app, core, output="core\napp\n")
        self.install("app", output="installed core 1-1\ninstalled app 1-1\n")
        self.lock.write_bytes(b"other writer")
        self.plan("-Sp", "--needed", "--asexplicit", "core")
        self.plan("-Sp", "--needed", "--asdeps", "app")
        for name, deps, flag in (("core", (), "--asexplicit"), ("app", ("core",), "--asdeps")):
            archive = self.bundle(name, *deps, version="2-1", gzip=(name == "app"))
            self.plan("-Sp", flag, name, output=f"{archive}\n")
            self.plan("--upgrade", "--print", flag, archive, output=f"{archive}\n")
            for op, target in (("-S", name), ("-U", archive)):
                self.call(op, "--noconfirm", flag, target, reject=True)
        self.query("-Qd", output="core 1-1\n")
        self.query("-Qe", output="app 1-1\n")

    def test_failed_replacement_rolls_back_the_old_reason(self):
        self.bundle("lib")
        self.bundle("app", "lib")
        self.install("app", output="installed lib 1-1\ninstalled app 1-1\n")

        def limit_file_size():
            signal.signal(signal.SIGXFSZ, signal.SIG_IGN)
            resource.setrlimit(resource.RLIMIT_FSIZE, (4096, 4096))

        for op, name, flag in (("-S", "lib", "--asexplicit"), ("-U", "app", "--asdeps")):
            with self.subTest(op=op, name=name):
                deps = ("lib",) if name == "app" else ()
                files = [(f"bin/{name}", b"x"*8192, 0o755)]
                archive = self.bundle(name, *deps, version="2-1", files=files)
                target = archive if op == "-U" else name
                before = contents(self.root)
                # Verify the original record was actually unlinked before
                # checking that rollback restored the same bytes and modes.
                with (self.local / f"{name}-1-1/desc").open("rb") as desc:
                    p = subprocess.run([self.binary, op, "-r", self.root, "--config", self.conf,
                                        "--noconfirm", flag, target], cwd=self.root, timeout=5,
                                       stdin=subprocess.DEVNULL, capture_output=True, umask=0o022,
                                       preexec_fn=limit_file_size)
                    self.assertEqual((p.returncode, p.stdout), (1, b""), p)
                    self.assertIn(b"failed to commit transaction", p.stderr)
                    self.assertEqual(os.fstat(desc.fileno()).st_nlink, 0)
                self.assertEqual(contents(self.root), before)
                self.reason(name, name == "lib")
                self.query("-Qqkk")

    def test_mutually_exclusive_even_for_previews(self):
        path = self.bundle("kit")
        for op, target in (("-S", "kit"), ("-U", path)):
            for flags in (FLAGS, FLAGS[::-1]):
                with self.subTest(op=op, flags=flags):
                    self.plan(op, "--noconfirm", *flags, target, reject=True)
                    self.plan(op + "p", *flags, target, reject=True)
            for flag in FLAGS:
                self.plan(op, flag, target, reject=True)
                self.plan(op, "--noconfirm", flag + "=1", target, reject=True)

    def test_invalid_operations_cannot_change_installed_reasons(self):
        archive = self.bundle("kit")
        self.install("kit", output="installed kit 1-1\n")
        # Each command would succeed without the reason override. In
        # particular, a parser that ignored it could really remove kit.
        for op, args in (("-Q", ["kit"]), ("-Qp", [archive]), ("-T", ["kit"]),
                         ("-R", ["--noconfirm", "kit"]), ("-Rp", ["kit"]),
                         ("-Sl", []), ("-Ss", ["kit"]), ("-Si", ["kit"])):
            for flag in FLAGS:
                with self.subTest(op=op, flag=flag):
                    self.plan(op, flag, *args, reject=True)
        self.reason("kit", False)
        self.query("-Qe", output="kit 1-1\n")


if __name__ == "__main__":
    unittest.main()
