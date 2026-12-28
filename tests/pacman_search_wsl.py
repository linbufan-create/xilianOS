# SPDX-License-Identifier: GPL-3.0-only
"""Read-only offline search/info checks for the production i386 pacman in WSL."""
import subprocess
import unittest

import pacman_sync_wsl as sync


APP = "Print the message of the day"
DATA = "Welcome messages"
SEARCH = (f"offline/motd 1.0-1 [installed]\n    {APP}\n"
          f"offline/motd-data 1.10-2 [installed: 1.8-7]\n    {DATA}\n"
          "offline/zeta 1-1\n    None\n")
APP_INFO = (
    "Repository     : offline\n"
    "Name           : motd\n"
    "Version        : 1.0-1\n"
    "Depends On     : motd-data>=1.9  codec<3\n"
    "Installed Size : 14 bytes\n"
    "Architecture   : i386\n"
    f"Description    : {APP}\n\n"
)
DATA_INFO = (
    "Repository     : offline\n"
    "Name           : motd-data\n"
    "Version        : 1.10-2\n"
    "Depends On     : None\n"
    "Installed Size : 7 bytes\n"
    "Architecture   : any\n"
    f"Description    : {DATA}\n\n"
)


class RepositoryQueries(unittest.TestCase):
    # Reuse the private root and ELF setup without inheriting mutating tests.
    setUp = sync.OfflineSync.setUp

    def describe(self, name, desc, *, stem=None, version="1-1", arch="i386", deps=(),
                 files=None, gzip=True):
        info = f"pkgname = {name}\npkgver = {version}\narch = {arch}\n"
        info += "".join(f"depend = {spec}\n" for spec in deps)
        raw = desc.encode("ascii") if isinstance(desc, str) else desc
        info = info.encode("ascii") + b"pkgdesc = " + raw + b"\n"
        if files is None:
            files = [("bin/" + name, b"payload", 0o644)]
        archive = sync.package((".PKGINFO", info, 0o644), *files)
        path = self.repo / ((stem or name) + (".pkg.tar.gz" if gzip else ".pkg.tar"))
        path.write_bytes(sync.member(archive) if gzip else archive)

    def catalog(self):
        # Neither archive names nor directory order match the desired sort.
        sync.OfflineSync.bundle(self, "zeta", stem="a")
        self.describe("motd-data", DATA, stem="b", version="1.10-2", arch="any", gzip=False)
        self.describe("motd", APP, stem="z", version="1.0-1", deps=("motd-data>=1.9", "codec<3"),
                      files=[("bin/motd", b"123456", 0o755), ("bin/greet", b"welcome\n", 0o644)])
        sync.local_record(self.local, "motd", "1.0-1", ["bin/motd", "bin/greet"])
        sync.local_record(self.local, "motd-data", "1.8-7", ["bin/motd-data"])
        self.lock.write_bytes(b"another transaction")

    def snapshot(self):
        # Include directory change times to catch transient locks or staging.
        entries = sync.tree(self.root)
        return entries, {p: (self.root / p).lstat().st_ctime_ns for p in [".", *entries]}

    def query(self, op, *args, output="", error="", fail=False, stdout=subprocess.PIPE):
        before = self.snapshot()
        p = subprocess.run([self.binary, op, "-r", self.root, "--config", self.conf, *args],
                           cwd=self.root, stdin=subprocess.DEVNULL, stdout=stdout,
                           stderr=subprocess.PIPE, timeout=5)
        self.assertEqual(self.snapshot(), before, p)
        self.assertEqual(p.returncode, 1 if error or fail else 0, p)
        if stdout == subprocess.PIPE:
            self.assertEqual(p.stdout, output.encode("ascii"), p)
        self.assertEqual(p.stderr, (f"{error}\n" if error else "").encode("ascii"), p)

    def test_sorted_search_with_locked_database(self):
        self.catalog()
        self.query("-Ss", output=SEARCH)
        self.query("--sync", "--search", "--quiet", output="motd\nmotd-data\nzeta\n")
        self.query("-Ssq", "mEsSaGE", output="motd\nmotd-data\n")
        self.query("--sync", "--search", "DAY", "moTD", "print THE",
                   output=f"offline/motd 1.0-1 [installed]\n    {APP}\n")
        self.query("-Ssq", "DATA", "welcome", "message", output="motd-data\n")
        self.query("-Ssq", "ZeTa", output="zeta\n")
        for terms in [("data", "print"), ("zeta", "day"), ("motdPrint",), ("None",),
                      ("codec",), ("bin/greet",), ("1.10-2",), ("offline",), ("i386",)]:
            with self.subTest(terms=terms):
                self.query("-Ss", *terms, fail=True)

    def test_literal_printable_terms(self):
        text = "C++ [abc] 100% %s = {v} #tag"
        self.describe("code", "\t  " + text + " \t")
        self.query("-Ss", "c++", "[ABC]", "#TAG", output=f"offline/code 1-1\n    {text}\n")
        self.query("-Ssq", "100%", "%s", " = ", "{v}", output="code\n")
        for term in ".*", "^code", "c.de", "[c]", "code$":
            self.query("-Ssq", term, fail=True)

    def test_exact_info_order_and_missing_targets(self):
        self.catalog()
        self.query("--sync", "--info", "motd-data", "motd", "motd-data",
                   output=DATA_INFO + APP_INFO + DATA_INFO)
        self.query("-Si", "motd", "missing", "motd-data", output=APP_INFO + DATA_INFO,
                   error="error: package 'missing' was not found")
        for name in "MOTD", "mot", "print":
            self.query("-Si", name, error=f"error: package '{name}' was not found")
        self.query("-Si", "zeta", output="Repository     : offline\nName           : zeta\n"
                   "Version        : 1-1\nDepends On     : None\nInstalled Size : 8 bytes\n"
                   "Architecture   : i386\nDescription    : None\n\n")

    def test_maximum_info_fields(self):
        name, version = "P" * 23, "2" * 21 + "-8"
        deps = [c * 23 + "<=" + version for c in "HGFEDCBA"]
        text = "".join(chr(i) for i in range(33, 127)) + " " + "z" * 32
        files = [(f"bin/f{i}", bytes([i]) * 8192, 0o755) for i in range(8)]
        self.describe(name, text, version=version, deps=deps, files=files)
        self.query("-Si", name, output=f"Repository     : offline\nName           : {name}\n"
                   f"Version        : {version}\nDepends On     : {'  '.join(deps)}\n"
                   "Installed Size : 65536 bytes\nArchitecture   : i386\n"
                   f"Description    : {text}\n\n")

    def test_description_and_term_bounds(self):
        self.query("-Ss", fail=True)
        self.query("-Si", "missing", error="error: package 'missing' was not found")
        text = "A" * 126 + "~"
        self.describe("full", text)
        self.describe("tiny", "!")
        self.query("-Ss", text.lower(), output=f"offline/full 1-1\n    {text}\n")
        self.query("-Ssq", "!", output="tiny\n")
        self.query("-Ssq", *(["a"] * 9), output="full\n")
        for term in "", "x" * 128, "\t", "a\nb", "\x1b", "\x7f", b"\x80":
            with self.subTest(term=term):
                self.query("-Ss", "full", term, error="error: invalid search term")

    def test_bad_description_rejects_entire_repository(self):
        self.describe("alpha", "valid")
        for bad in [b"", b" \t ", b"x" * 128, b"a\tb", b"a\0b", b"a\rb", b"a\x1b[31m",
                    b"a\x7fb", b"\xc2\x80", b"first\npkgdesc = second"]:
            with self.subTest(desc=bad):
                self.describe("zulu", bad)
                for op in "-Ss", "-Si":
                    self.query(op, "alpha", error="error: cannot read offline repository")

    def test_invalid_queries_do_not_install(self):
        self.describe("app", "Example")
        self.query("-Si", error="error: invalid option: --info requires at least one package name")
        conflict = "error: invalid option: select one offline query"
        for op in "-Sii", "-Sis", "-Sls", "-Sli":
            self.query(op, "--noconfirm", "app", error=conflict)
        self.query("--sync", "--info", "--search", "app", error=conflict)
        self.query("-Ssy", "app", error="invalid option or missing argument: -Ssy")
        self.query("--sync", "--search", "--refresh", "app",
                   error="invalid option or missing argument: --refresh")
        quiet = "error: invalid option: --quiet requires --list or --search for offline sync"
        self.query("-Siq", "app", error=quiet)
        for name in "", "../app", "app>=1", "x" * 24:
            self.query("-Si", "app", name, error=f"error: invalid package name: {name}")

    def test_repeated_info_cannot_turn_into_install(self):
        # Linux accepts a longer argument than the board shell. At the old
        # 16-bit counter boundary the info flag must never wrap back to zero.
        self.describe("app", "Example")
        self.query("-S" + "i" * 65536, "--noconfirm", "app",
                   error="error: invalid option: select one offline query")

    def test_output_failures(self):
        self.catalog()
        with open("/dev/full", "wb") as full:
            for op in "-Ss", "-Ssq", "-Si":
                self.query(op, "motd", fail=True, stdout=full)


if __name__ == "__main__":
    unittest.main()
