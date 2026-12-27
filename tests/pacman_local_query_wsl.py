# SPDX-License-Identifier: GPL-3.0-only
"""Check local owners and version-aware dependency reports with the i386 ELF."""
import os
import unittest

import pacman_search_wsl as search
import pacman_sync_wsl as sync


BAD_FILES = "error: cannot read ownership records"
BAD_DESC = "error: cannot read installed dependencies"


def info(name, version="1-1", *, depends=(), required=()):
    return (f"Name           : {name}\nVersion        : {version}\n"
            f"Depends On     : {'  '.join(depends) or 'None'}\n"
            f"Required By    : {'  '.join(required) or 'None'}\n\n")


class LocalQueries(unittest.TestCase):
    # Every query checks stdout, stderr, status and the complete private tree,
    # including directory change times and inode identity, before and after.
    setUp = sync.OfflineSync.setUp
    snapshot = search.RepositoryQueries.snapshot
    query = search.RepositoryQueries.query

    def record(self, name, *deps, version="1-1", files=()):
        directory = sync.local_record(self.local, name, version, files)
        if deps:
            with (directory / "desc").open("a", encoding="ascii") as f:
                f.write("%DEPENDS%\n" + "\n".join(deps) + "\n\n")
        return directory

    def test_real_install_and_locked_queries(self):
        # Exercise both actual single- and multi-file transaction records.
        sync.OfflineSync.bundle(self, "words", version="1.10-2", gzip=True)
        sync.OfflineSync.bundle(self, "motd", "words>=1.9", files=[
            ("bin/motd", b"app", 0o755), ("bin/banner", b"data", 0o644)])
        sync.OfflineSync.call(self, "-S", "--noconfirm", "motd",
                              output="installed words 1.10-2\ninstalled motd 1-1\n")
        self.lock.write_bytes(b"another transaction")
        (self.repo / "ignored.pkg.tar").write_bytes(b"local queries must ignore the repository")
        app = info("motd", depends=["words>=1.9"])
        lib = info("words", "1.10-2", required=["motd"])
        self.query("-Qi", output=app + lib)
        self.query("--query", "--info", "words", "motd", "words", output=lib + app + lib)
        banner, words, motd = (self.bin / name for name in ("banner", "words", "motd"))
        self.query("-Qo", words, banner, motd, output=(
            f"{words} is owned by words 1.10-2\n{banner} is owned by motd 1-1\n"
            f"{motd} is owned by motd 1-1\n"))
        self.query("--query", "--owns", "--quiet", banner, words, banner,
                   output="motd\nwords\nmotd\n")

    def test_direct_reverse_edges_and_version_ranges(self):
        self.record("core", version="1.10-2")
        matched = ["core", "core=1.10", "core=1.10-2", "core>=1.9", "core<1.10-3",
                   "core>1.10-1", "core<=1.10-2", "core>=1.10-2", "core>1.9-9"]
        missed = ["core=1.10-1", "core>=1.10-3", "core<1.10", "core>1.10", "core<=1.9",
                  "core-tools", "missing"]
        consumers = [f"consumer-{i:02}" for i in range(len(matched))]
        for name, spec in reversed(list(zip(consumers, matched))):
            self.record(name, spec)
        for i, spec in enumerate(missed):
            self.record(f"broken-{i}", spec)
        self.record("leaf", "consumer-00", "absent>=1", "broken-0")
        self.query("-Qi", "core", output=info("core", "1.10-2", required=consumers))
        self.query("-Qi", "consumer-00", "broken-0", "leaf", output=(
            info("consumer-00", depends=["core"], required=["leaf"]) +
            info("broken-0", depends=["core=1.10-1"], required=["leaf"]) +
            info("leaf", depends=["consumer-00", "absent>=1", "broken-0"])))

    def test_empty_and_mixed_queries(self):
        self.query("-Qi", fail=True)
        self.query("-Qo", self.conf, error=f"error: No package owns {self.conf}")
        self.record("pacman", version="3.5.4-1", files=["bin/pacman", "pm.conf"])
        self.query("-Qi", "pacman", "Pacman", "pacman", output=info("pacman", "3.5.4-1") * 2,
                   error='error: package "Pacman" not found')
        self.query("-Qo", self.conf, self.binary, self.conf,
                   output=f"{self.conf} is owned by pacman 3.5.4-1\n" * 2,
                   error=f"error: No package owns {self.binary}")
        self.query("-Qoq", self.conf, self.bin / "absent", output="pacman\n",
                   error=f"error: invalid ownership path: {self.bin}/absent")
        self.query("-Qoq", self.binary, error=f"error: No package owns {self.binary}")

    def test_full_unsorted_record(self):
        # The local reader supports all eight literal dependencies and eight
        # paths at once. Installation normally sorts paths, bootstrap need not.
        name, version = "p" * 23, "1" * 21 + "-3"
        deps = [c * 23 + ">=" + version for c in "hgfedcba"]
        files = ["bin/" + c * 27 for c in "hegfadcb"]
        self.record(name, *deps, version=version, files=files)
        targets = [self.root / path for path in files]
        for target in targets:
            target.write_bytes(b"file")
        self.query("--query", "--info", name, output=info(name, version, depends=deps))
        self.query("-Qoq", *targets, output=(name + "\n") * len(files))

    def test_exact_canonical_paths(self):
        nested = self.root / "usr/bin"
        nested.mkdir(parents=True)
        leaf = "a" * 23
        target = nested / leaf  # 31 bytes relative to the root.
        target.write_bytes(b"nested")
        plain = self.bin / leaf
        plain.write_bytes(b"other package")
        self.record("nested", files=["usr/", "usr/bin/" + leaf])
        self.record("plain", files=["bin/" + leaf])
        self.query("-Qo", "-q", target, plain, output="nested\nplain\n")
        (self.root / "link").symlink_to(nested)
        (self.bin / "link").symlink_to(target)
        for path in [self.bin, self.root, "/tmp", f"bin/{leaf}", f"{self.root}//bin/{leaf}",
                     f"{self.bin}/./{leaf}", f"{self.bin}/../bin/{leaf}", f"{target}/",
                     f"{self.root}/link/{leaf}", self.bin / "link", f"{self.root}/bin\\{leaf}"]:
            with self.subTest(path=path):
                self.query("-Qo", path, error=f"error: invalid ownership path: {path}")
        os.link(plain, self.bin / "hardlink")
        self.query("-Qo", plain, error=f"error: invalid ownership path: {plain}")

    def test_selected_root_is_a_directory_boundary(self):
        # A sibling with the same textual prefix is not under the selected root.
        root = self.root / "tree"
        sibling = self.root / "tree2"
        for folder in root, sibling:
            (folder / "bin").mkdir(parents=True)
            (folder / "bin/tool").write_bytes(b"file")
        (root / "db/local").mkdir(parents=True)
        sync.local_record(root / "db/local", "owner", "1-1", ["bin/tool"])
        outside = sibling / "bin/tool"
        self.query("-Qoq", "--root", root, root / "bin/tool", outside, output="owner\n",
                   error=f"error: invalid ownership path: {outside}")

    def test_malformed_and_ambiguous_file_lists(self):
        target = self.bin / "app"
        target.write_bytes(b"payload")
        self.record("app", files=["bin/app"])
        # Even after finding the first owner, check all other records.
        path = self.record("zulu", files=["bin/spare"]) / "files"
        good = path.read_bytes()
        self.query("-Qqo", target, output="app\n")
        entries = ["bin/app", "bin/spare\nbin/spare", "../other", "/bin/x", "bin/./x",
                   "bin//x", "bin\\x", "bin/x\0tail", "x" * 32,
                   "\n".join(f"bin/f{i}" for i in range(9))]
        for data in [b"", b"%UNKNOWN%\nx\n\n", good[:-1], good + good,
                     *(f"%FILES%\n{s}\n\n".encode() for s in entries)]:
            with self.subTest(data=data):
                path.write_bytes(data)
                self.query("-Qo", target, error=BAD_FILES)
        path.write_bytes(good)
        self.reject_record_aliases(path, "-Qo", target, BAD_FILES)

    def test_entire_dependency_graph_checked_before_printing(self):
        self.record("core")
        path = self.record("zulu", "core") / "desc"
        good = path.read_bytes()
        self.query("-Qi", "core", output=info("core", required=["zulu"]))
        for data in [b"", good[:-1], good + b"%DEPENDS%\nmore\n\n",
                     good.replace(b"zulu", b"other"), good.replace(b"1-1", b"1-2"),
                     *(good.replace(b"core", s) for s in (b"zulu", b"core>", b"core\0",
                                                          b"core\ncore>=1"))]:
            with self.subTest(data=data):
                path.write_bytes(data)
                self.query("-Qi", "core", error=BAD_DESC)
                self.query("-Qi", error=BAD_DESC)
        path.write_bytes(good)
        self.reject_record_aliases(path, "-Qi", "core", BAD_DESC)

    def reject_record_aliases(self, path, op, target, error):
        moved = path.rename(self.root / "saved")
        self.query(op, target, error=error)
        path.symlink_to(moved)
        self.query(op, target, error=error)
        path.unlink()
        os.link(moved, path)
        self.query(op, target, error=error)

    def test_invalid_cache_is_not_a_missing_package(self):
        self.record("config", files=["pm.conf"])
        (self.local / "corrupt").mkdir()
        # The failed cache scan must not expose partial ownership, print
        # parser errors to stdout or convert an I/O failure into a miss.
        diagnostic = "error: invalid name for database entry 'corrupt'\n"
        self.query("-Qoq", self.conf, error=diagnostic + BAD_FILES)
        for names in [(), ("config",), ("absent",), ("absent", "config", "config")]:
            with self.subTest(names=names):
                self.query("-Qi", *names,
                           error=diagnostic + "error: cannot read local package database")

    def test_redirected_package_directory_invalidates_cache(self):
        self.record("name", files=["pm.conf"])
        outside = sync.local_record(self.root, "other", "1-1", ["bin/other"])
        (self.local / "other-1-1").symlink_to(outside, target_is_directory=True)
        self.query("-Qi", error="error: cannot read local package database")
        self.query("-Qi", "name", error="error: cannot read local package database")
        self.query("-Qoq", self.conf, error=BAD_FILES)

    def test_invalid_options(self):
        self.query("-Qo", error="error: no file was specified for --owns")
        conflict = "error: invalid option: conflicting local query flags"
        for op in "-Qiq", "-Qoi", "-Qol", "-Qok", "-Qil", "-Qik", "-Qii":
            with self.subTest(op=op):
                self.query(op, "app", error=conflict)
        self.query("--query", "--owns", "--info", self.conf, error=conflict)
        self.query("-Q" + "i" * 65536, error=conflict)

    def test_output_failure(self):
        self.record("config", files=["pm.conf"])
        with open("/dev/full", "wb") as full:
            self.query("-Qi", "config", fail=True, stdout=full)
            self.query("-Qo", self.conf, fail=True, stdout=full)
            self.query("-Qoq", self.conf, fail=True, stdout=full)


if __name__ == "__main__":
    unittest.main()
