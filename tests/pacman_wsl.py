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
        for opt in ("-S", "-Qi", "--sync", "--unknown"):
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
