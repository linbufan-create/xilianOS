# SPDX-License-Identifier: GPL-3.0-only
"""Run the built Linux i386 ELF in WSL Ubuntu: python3 tests/pacman_wsl.py -v"""
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest


IMAGE = Path(__file__).resolve().parents[1] / "build/pacman.elf"


def package(local, name, version, files):
    entry = local / f"{name}-{version}"
    entry.mkdir()
    (entry / "desc").write_text(f"%NAME%\n{name}\n\n%VERSION%\n{version}\n\n")
    (entry / "files").write_text("%FILES%\n" + "".join(f"{path}\n" for path in files) + "\n")
    return entry


def snapshot(root):
    # Exclude access time: reading the database is expected to change it.
    state = {}
    for path in [root, *root.rglob("*")]:
        st = path.lstat()
        state[path.relative_to(root)] = (st.st_mode, st.st_mtime_ns,
                                         path.read_bytes() if path.is_file() else None)
    return state


class Pacman(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory(dir="/tmp")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.binary = self.root / "pacman"
        self.binary.write_bytes(IMAGE.read_bytes())
        self.binary.chmod(0o700)
        self.db = self.root / "db"
        self.local = self.db / "local"
        self.local.mkdir(parents=True)
        self.conf = self.root / "pm.conf"
        self.conf.write_text("[options]\n")
        self.paths = ["-r", self.root, "-b", self.db, "--config", self.conf]
        package(self.local, "zeta", "2-1", ["bin/zeta"])
        self.lib = package(self.local, "lib-core", "1.2-3", ["usr/", "usr/lib/test.so"])

    def invoke(self, *args):
        before = snapshot(self.root)
        p = subprocess.run([self.binary, *args], cwd=self.root, stdin=subprocess.DEVNULL,
                           capture_output=True, text=True, timeout=5)
        self.assertEqual(before, snapshot(self.root), f"filesystem changed on {args!r}")
        self.assertGreaterEqual(p.returncode, 0, p)
        return p

    def success(self, expected, *args):
        p = self.invoke(*args)
        self.assertEqual((p.returncode, p.stdout, p.stderr), (0, expected, ""), p)

    def failure(self, diagnostic, *args):
        p = self.invoke(*args)
        self.assertGreater(p.returncode, 0, p)
        self.assertIn(diagnostic, p.stdout + p.stderr, p)

    def test_version_and_queries(self):
        p = self.invoke("--version")
        self.assertEqual(p.returncode, 2)  # pacman 3.5.4 help/version convention
        self.assertIn("Pacman v3.5.4 - libalpm v6.0.4", p.stdout)
        self.success("lib-core 1.2-3\nzeta 2-1\n", "-Q", *self.paths)
        self.success("lib-core\nzeta\n", *self.paths, "-Qq")
        self.success("zeta\nlib-core\n", "--query", "--quiet", *self.paths, "zeta", "lib-core")
        self.success("lib-core 1.2-3\n", "-Q", *self.paths, "lib-core")

    def missing_deps(self, expected, *args):
        p = self.invoke(*args)
        self.assertEqual((p.returncode, p.stdout, p.stderr), (127, expected, ""), p)

    def test_deptest_targets_and_order(self):
        # CLI arguments can repeat or exceed the per-package .PKGINFO limit.
        self.success("", "-T", *self.paths)
        self.success("", *self.paths, "--deptest", "zeta", "lib-core", "zeta")
        self.missing_deps("z\nlib\nlib-core>1.2\nz\nlib-core<1.2-3\na\nz\n",
                          "-T", *self.paths, "z", "lib", "zeta", "lib-core>1.2", "z",
                          "lib-core=1.2-3", "lib-core<1.2-3", "a", "z")
        # Literal names only. Neither partial names nor package-version names match.
        self.missing_deps("core\nlib-core-1.2-3\nZeta\n", "--deptest", *self.paths,
                          "core", "lib-core-1.2-3", "Zeta")

    def test_deptest_versions_and_releases(self):
        self.success("", "-T", *self.paths, "lib-core=1.2", "lib-core=1.2-3",
                     "lib-core<=1.2", "lib-core>=1.2", "lib-core<1.2-4", "lib-core>1.2-2",
                     "lib-core=01.02-03", "lib-core>1.2rc", "lib-core<1.10")
        self.missing_deps("lib-core=1.2-2\nlib-core>1.2\nlib-core>=1.2-4\nlib-core<=1.2-2\n",
                          "--deptest", *self.paths, "lib-core=1.2-2", "lib-core>1.2",
                          "lib-core>=1.2-4", "lib-core<=1.2-2")

    def test_deptest_upstream_vercmp(self):
        # Read the pinned 3.5.4 upstream vectors as data. Epoch syntax is
        # excluded by this port and tested as an invalid target separately.
        from hashlib import sha256
        script = IMAGE.parent / "pacman-3.5.4/test/util/vercmptest.sh"
        raw = script.read_bytes()
        self.assertEqual(sha256(raw).hexdigest(),
                         "27a1c3e7361bb6714343cd78524bd5a2d9de7c977992f7bf282339a09804891b")
        pairs = [line.split()[1:] for line in raw.decode().splitlines()
                 if line.startswith("runtest ") and ":" not in line]
        self.assertEqual(len(pairs), 29)
        for i, (a, b, sign) in enumerate(pairs):
            directions = ((a, b, int(sign)), (b, a, -int(sign)))
            for mirror, (installed, wanted, cmp) in enumerate(directions):
                with self.subTest(installed=installed, wanted=wanted, cmp=cmp):
                    name = f"dep{i}m{mirror}"
                    # Local package directories require a release. The
                    # mixed-release cases in this corpus all use release 1.
                    version = installed if "-" in installed else installed + "-1"
                    package(self.local, name, version, [])
                    ops = {"=": cmp == 0, ">": cmp > 0, ">=": cmp >= 0,
                           "<": cmp < 0, "<=": cmp <= 0}
                    args = [name + op + wanted for op in ops]
                    missing = "".join(name + op + wanted + "\n" for op in ops if not ops[op])
                    self.missing_deps(missing, "-T", *self.paths, *args)

    def test_deptest_invalid_targets(self):
        for target in ("", "-bad", " abc", "lib-core ", "a b", "name<", "name>=",
                       "name==1", "name=>1", "name=1:2", "name=1-beta", "abc=1-2-3",
                       "libc.so", "lib:foo.so.1", "a|b", "../escape", "x" * 24, "a=" + "1" * 24):
            with self.subTest(target=target):
                # A late syntax error must not print earlier missing names.
                p = self.invoke("-T", *self.paths, "--", "unknown", target, "zeta")
                self.assertEqual((p.returncode, p.stdout, p.stderr),
                                 (1, "", f"error: invalid dependency: {target}\n"), p)
        for opt in ("-Tq", "-Tk"):
            self.failure("invalid option", opt, *self.paths, "zeta")
        self.failure("only one operation", "-QT", *self.paths, "zeta")

    def test_deptest_config_and_lock(self):
        other = self.root / "alternate"
        (other / "local").mkdir(parents=True)
        package(other / "local", "zeta", "8-1", [])
        self.conf.write_text(f"[options]\nDBPath = {other}\n")
        (other / "db.lck").write_text("existing lock")
        self.success("", "--deptest", "--root", self.root, f"--config={self.conf}", "zeta=8")
        self.missing_deps("zeta=2\n", "-T", "-r", self.root, "--config", self.conf, "zeta=2")
        self.success("", "-T", *self.paths, "zeta=2", "lib-core")

    def test_deptest_invalid_database(self):
        # Bad cache data cannot satisfy an installed name or masquerade as
        # a missing dependency with the normal status 127.
        invalid = self.local / "broken"
        invalid.mkdir()
        for target in ("zeta", "unknown"):
            p = self.invoke("-T", *self.paths, target)
            self.assertEqual((p.returncode, p.stdout, p.stderr),
                             (1, "error: invalid name for database entry 'broken'\n", ""), p)
        invalid.rmdir()
        package(self.local, "lib-core", "9-1", [])
        p = self.invoke("--deptest", *self.paths, "lib-core", "unknown")
        self.assertEqual((p.returncode, p.stdout, p.stderr),
                         (1, "error: duplicated database entry 'lib-core'\n", ""), p)

    def test_deptest_output_failure(self):
        before = snapshot(self.root)
        with open("/dev/full", "wb") as full:
            p = subprocess.run([self.binary, "-T", *self.paths, "unknown"], stdout=full,
                               stderr=subprocess.PIPE, timeout=5)
        self.assertEqual(p.returncode, 1, p)
        self.assertEqual(snapshot(self.root), before)

    def test_file_lists_are_read_on_each_run(self):
        self.success(f"lib-core {self.root}/usr/\nlib-core {self.root}/usr/lib/test.so\n"
                     f"zeta {self.root}/bin/zeta\n", "-Ql", *self.paths)
        files = self.lib / "files"
        files.write_text("%FILES%\nshare/updated\n\n%BACKUP%\netc/ignore\n\n")
        self.success(f"{self.root}/share/updated\n", "-Qql", *self.paths, "lib-core")
        files.write_text("%FILES%\n\n")
        self.success("", "--query", "--list", *self.paths, "lib-core")
        files.unlink()
        self.failure("could not open file", "-Ql", *self.paths, "lib-core")

    def test_check_counts_and_quiet(self):
        (self.root / "usr/lib").mkdir(parents=True)
        (self.root / "usr/lib/test.so").write_bytes(b"present")
        (self.root / "bin").mkdir()
        exe = self.root / "bin/zeta"
        exe.write_bytes(b"anything")
        package(self.local, "empty", "1-1", [])
        self.success("empty: 0 total files, 0 missing files\n"
                     "lib-core: 2 total files, 0 missing files\n"
                     "zeta: 1 total file, 0 missing files\n", "-Qk", *self.paths)
        self.success("", "--query", "--quiet", "--check", *self.paths)
        self.success(f"zeta {exe}\nzeta: 1 total file, 0 missing files\n",
                     "-Qlk", *self.paths, "zeta")
        # 3.5.4 checks existence, not permissions, timestamps or content.
        exe.write_bytes(b"changed")
        self.success("", "-Qqk", *self.paths, "zeta")
        exe.unlink()
        p = self.invoke("-Qk", *self.paths, "zeta", "lib-core")
        self.assertEqual((p.returncode, p.stdout, p.stderr),
                         (1, f"warning: zeta: {exe} (No such file or directory)\n"
                          "zeta: 1 total file, 1 missing file\n"
                          "lib-core: 2 total files, 0 missing files\n", ""), p)
        p = self.invoke("-Qqk", *self.paths)
        self.assertEqual((p.returncode, p.stdout, p.stderr), (1, f"zeta {exe}\n", ""), p)

    def test_check_missing_parents_and_targets(self):
        p = self.invoke("--query", "--check", *self.paths, "lib-core")
        self.assertEqual((p.returncode, p.stdout, p.stderr),
                         (1, f"warning: lib-core: {self.root}/usr/ (No such file or directory)\n"
                          f"warning: lib-core: {self.root}/usr/lib/test.so (No such file or directory)\n"
                          "lib-core: 2 total files, 2 missing files\n", ""), p)
        p = self.invoke("-Qkq", *self.paths, "missing", "lib-core")
        self.assertEqual((p.returncode, p.stdout, p.stderr),
                         (1, f"lib-core {self.root}/usr/\nlib-core {self.root}/usr/lib/test.so\n",
                          'error: package "missing" not found\n'), p)

    def test_check_rejects_unreadable_metadata_and_unsafe_paths(self):
        files = self.lib / "files"
        (self.root / "alias").symlink_to(self.root / "db")
        # A leaf symlink itself exists. Do not traverse a symlink to a directory.
        files.write_text("%FILES%\nalias\n\n")
        self.success("", "-Qqk", *self.paths, "lib-core")
        for path in ("/pm.conf", "../pm.conf", "db/../pm.conf", "db//local",
                     "db/./local", "db\\local", "alias/local", "alias/"):
            with self.subTest(path=path):
                files.write_text(f"%FILES%\n{path}\n\n")
                p = self.invoke("-Qk", *self.paths, "lib-core")
                self.assertEqual((p.returncode, p.stdout, p.stderr),
                                 (1, "", "error: lib-core: unsafe package path\n"), p)
        files.write_text("%FILES%\n" + "f" * 512 + "\n\n")
        self.failure("path too long", "-Qk", *self.paths, "lib-core")
        for data in ("%UNKNOWN%\n", "%FILES%\nf\0oo\n", None):
            with self.subTest(data=data):
                if data is None:
                    files.unlink()
                else:
                    files.write_text(data)
                p = self.invoke("-Qk", *self.paths, "lib-core")
                diagnostic = (f"error: could not open file {files}: No such file or directory\n"
                              if data is None else "")
                self.assertEqual((p.returncode, p.stdout, p.stderr),
                                 (1, diagnostic, "error: lib-core: could not read file list\n"), p)

    def test_directory_changes_and_multiple_getdents(self):
        # More than one 512-byte readdir buffer, in reverse creation order.
        names = [f"bundle-{i:02}" for i in range(24)]
        for name in reversed(names):
            package(self.local, name, "4.0-2", [])
        expected = "".join(name + "\n" for name in names + ["lib-core", "zeta"])
        self.success(expected, "-Qq", *self.paths)

    def test_dbpath_precedence(self):
        other = self.root / "other"
        (other / "local").mkdir(parents=True)
        package(other / "local", "alt", "3-8", ["bin/alt"])
        self.conf.write_text(f"# alternate database\n[options]\n DBPath = {other} # local\n")
        self.success("alt 3-8\n", "--query", f"--root={self.root}", f"--config={self.conf}")
        self.success("zeta 2-1\n", "-Q", *self.paths, "zeta")

    def test_missing_target_and_paths(self):
        p = self.invoke("-Q", *self.paths, "missing", "zeta")
        self.assertEqual((p.returncode, p.stdout, p.stderr),
                         (1, "zeta 2-1\n", 'error: package "missing" not found\n'))
        absent = self.root / "absent"
        self.failure("problem setting dbpath", "-Q", *self.paths, "--dbpath", absent)
        self.failure("problem setting rootdir", "-Q", *self.paths, "--root", absent)
        self.failure("could not be read", "-Q", *self.paths, "--config", absent)

    def test_invalid_records_and_duplicate_names(self):
        for data in ("#"+ "x" * 510 + "DBPath = /other\n", "# ignored\0tail\n"):
            self.conf.write_text("[options]\n" + data)
            self.assertNotEqual(self.invoke("-Q", *self.paths).returncode, 0)
        self.conf.write_text("[options]")  # no final LF is valid
        self.success("zeta 2-1\n", "-Q", *self.paths, "zeta")
        self.assertNotEqual(self.invoke("-Q", *self.paths, "--config", "/" + "a"*512).returncode, 0)
        for text in ("%FILES%\n" + "f"*1024 + "\n", "%FILES%\nabc\0def\n", "%UNKNOWN%\n"):
            (self.lib / "files").write_text(text)
            p = self.invoke("-Ql", *self.paths, "lib-core")
            self.assertEqual((p.returncode, p.stdout), (1, ""))
        package(self.local, "lib-core", "9-1", [])
        self.failure("duplicated database entry", "-Q", *self.paths, "lib-core")

    def test_output_failure(self):
        with open("/dev/full", "wb") as full:
            p = subprocess.run([self.binary, "-Q", *self.paths], stdout=full,
                               stderr=subprocess.PIPE, timeout=5)
        self.assertEqual(p.returncode, 1)

    def test_unsupported_operations_and_configuration(self):
        for opt in ("-U", "-R"):
            self.failure("specify --noconfirm", opt, *self.paths, "zeta")
        for opt in ("-S", "-Qii", "--sync", "--unknown"):
            with self.subTest(option=opt):
                self.failure("invalid option", opt, *self.paths, "zeta")
        for body, error in (("[repo]\n", "unsupported section"),
                            ("DBPath = /tmp\n", "must belong to a section"),
                            ("[options]\nInclude = /tmp\n", "not recognized")):
            with self.subTest(config=body):
                self.conf.write_text(body)
                self.failure(error, "-Q", *self.paths)


if __name__ == "__main__":
    unittest.main()
