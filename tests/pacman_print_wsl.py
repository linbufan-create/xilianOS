# SPDX-License-Identifier: GPL-3.0-only
"""Run the production Linux i386 ELF's -Sp, -Up and -Rp plans in private WSL trees."""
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
        extra = self.bundle("extra")
        self.plan("-Sp", *names, reject=True)
        # An overfull sync catalog must have no bearing on explicit paths.
        self.plan("-Up", *reversed(paths), output="".join(f"{path}\n" for path in paths))
        self.plan("-Up", *paths, extra, reject=True)
        self.plan("-Up", *paths[:-1], paths[0], reject=True)

    def test_existing_lock_survives_database_version_failure(self):
        file = self.bundle("fresh")
        self.lock.write_bytes(b"another writer")
        # A depends file makes the upstream local backend report version 1.
        # This rejects the NOLOCK transaction *during* alpm_trans_init.
        old = self.local / "old-1"
        old.mkdir()
        (old / "depends").write_bytes(b"")
        self.plan("-Sp", "fresh", reject=True)
        self.plan("-Up", file, reject=True)
        self.assertEqual(self.lock.read_bytes(), b"another writer")
        self.lock.unlink()
        self.plan("-Sp", "fresh", reject=True)
        self.plan("-Up", file, reject=True)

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

    def test_previews_validate_the_root_without_taking_a_lock(self):
        self.bundle("app")
        data = self.bundle("data")
        self.install("app", output="installed app 1-1\n")
        alternate = self.root / "other"
        (alternate / "local").mkdir(parents=True)
        (alternate / "db.lck").write_bytes(b"other owner")
        self.lock.write_bytes(b"local owner")
        for command, target in (("-Sp", "data"), ("-Rp", "app"), ("-Up", data)):
            self.plan(command, "--dbpath", alternate, target,
                      error="error: invalid transaction root")
        # Even with a mode probe in the way, printing checks the installed
        # bytes without trying to create a temporary executable.
        (self.bin / ".pm-mode").write_bytes(b"keep")
        self.plan("-Rp", "app", output="app-1-1\n")
        self.plan("-Sp", "data", output=f"{self.repo}/data.pkg.tar\n")
        self.plan("-Up", data, output=f"{data}\n")

    def test_archive_paths_sizes_and_dependency_order_match_commit(self):
        core = self.bundle("core", version="1.10-2", stem="raw %s %n")
        tool = self.bundle("tool", "core>=1.9", gzip=True, stem="z",
                           files=[("bin/tool", b"z"*8192, 0o755)])
        app = self.bundle("app", "tool", "core=1.10", stem="a")
        (self.repo / "bad.pkg.tar").write_bytes(b"unrelated broken archive")
        # Retain spelling, spaces and literal percent signs in a relative
        # argument. Each size and path follows its package after reordering.
        rel = f"./repo/{core.name}"
        args = app, rel, tool
        self.plan("-Up", rel, output=f"{rel}\n")
        self.plan("-Up", *args, output=f"{rel}\n{tool}\n{app}\n")
        self.lock.write_bytes(b"another transaction")
        self.plan("--upgrade", "--print", "--print-format", "%r/%n %v %l %s %%v", *args,
                  output=f"local/core 1.10-2 {rel} {core.stat().st_size} %v\n"
                         f"local/tool 1-1 {tool} {tool.stat().st_size} %v\n"
                         f"local/app 1-1 {app} {app.stat().st_size} %v\n")
        self.lock.unlink()
        self.call("-U", "--noconfirm", *args,
                  output="installed core 1.10-2\ninstalled tool 1-1\ninstalled app 1-1\n")
        self.query("-Qqkk")

    def test_archive_preflight_errors_never_print_a_partial_plan(self):
        leaf = self.bundle("leaf")
        duplicate = self.bundle("leaf", version="3-1", stem="other")
        app = self.bundle("app", "core>=2")
        provider = self.bundle("core", version="2-1")
        old = self.bundle("core", version="1-1", stem="old")
        a = self.bundle("a", "b")
        b = self.bundle("b", "a")
        overlap = self.bundle("overlap", files=[("bin/leaf", b"conflict", 0o755)])
        broken = self.bundle("broken", gzip=True)
        broken.write_bytes(broken.read_bytes()[:-2])
        # A valid archive whose path would forge another output line.
        multiline = self.bundle("multi", stem="real\nforged")
        self.plan("-Up", multiline, reject=True)
        link = self.root / "link"
        link.symlink_to(provider)
        for targets in [(duplicate,), (app,), (app, old), (a, b), (overlap,), (broken,),
                        (multiline,), (link,), (self.repo / "absent",), (self.repo,), ("",)]:
            with self.subTest(targets=targets):
                self.plan("-Up", leaf, *targets, reject=True)
        # The provider in repo/ only counts if explicitly named.
        self.plan("-Up", leaf, app, provider, output=f"{leaf}\n{provider}\n{app}\n")
        (self.bin / "app").write_bytes(b"unmanaged")
        self.plan("-Up", leaf, app, provider, reject=True)

    def test_archive_upgrade_checks_dependencies_and_installed_fingerprints(self):
        core = self.bundle("core", version="1.9-1")
        app = self.bundle("app", "core<2")
        self.call("-U", "--noconfirm", app, core,
                  output="installed core 1.9-1\ninstalled app 1-1\n")
        self.lock.write_bytes(b"foreign lock")
        leaf = self.bundle("leaf", "core>=1.9")
        self.plan("-Up", leaf, output=f"{leaf}\n")
        self.plan("-Up", core, reject=True)
        for version in ("1.8-1", "2-1"):
            self.plan("-Up", self.bundle("core", version=version), reject=True)
        new = self.bundle("core", version="1.10-1", gzip=True)
        self.plan("-Up", "--print-format=%r:%n-%v %s", new,
                  output=f"local:core-1.10-1 {new.stat().st_size}\n")
        self.plan("-Up", leaf, new, reject=True)
        record = self.local / "core-1.9-1"
        for path in (self.bin / "core", record / "desc", record / "files"):
            with self.subTest(path=path):
                original = path.read_bytes()
                path.write_bytes(original[:-1] + b"!")
                self.plan("-Up", new, reject=True)
                path.write_bytes(original)
        self.plan("-Up", new, output=f"{new}\n")
        self.query("-Qqkk")

    def test_archive_invalid_options_and_output_errors(self):
        first = self.bundle("first")
        last = self.bundle("last", gzip=True)
        for args in (("-Up",), ("-Upq", first), ("-Up", "--needed", first),
                     ("-Up", "--noconfirm", first),
                     ("--upgrade", "--print", "--noconfirm", first),
                     ("-U", "--file", first), ("-U", "--print-format=%n", first),
                     ("-U", "--noconfirm", "--print-format=%n", first),
                     ("-U", "--noconfirm", "--print-format", "%n", first, last),
                     ("-Up", "--print-format=%n", "--print-format=%v", first)):
            with self.subTest(args=args):
                self.plan(*args, reject=True)
        self.plan("-Up", "--print-format", "x"*125 + "%n", first,
                  output="x"*125 + "first\n")
        with open("/dev/full", "wb") as full:
            self.plan("-Up", first, fail=True, stdout=full)
            self.plan("-Up", "--print-format=%l %s", first, last, fail=True, stdout=full)

    def test_removal_default_and_format_use_installed_bytes(self):
        files = [("bin/z", b"A"*8192, 0o755), ("bin/a", b"b\0c", 0o644)]
        archive = self.bundle("star-kit", version="1.10-12", files=files, gzip=True)
        self.install("star-kit", output="installed star-kit 1.10-12\n")
        # The local plan must not require a valid repository. Neither the
        # archive length nor a newer offline candidate is the installed size.
        archive.write_bytes(b"bad archive")
        self.bundle("star-kit", version="2-1")
        self.plan("-Rp", "star-kit", output="star-kit-1.10-12\n")
        fmt = "%r/%n %v %s %l %%s"
        expected = "local/star-kit 1.10-12 8195 star-kit-1.10-12 %s\n"
        self.plan("--remove", "--print", "--print-format", fmt, "star-kit", output=expected)
        self.query("-Qqkk")

    def test_removal_eight_targets_in_commit_order_and_ninth_rejected(self):
        # Install a ninth package outside the eight-entry offline catalog.
        extra = self.bundle("extra")
        self.call("-U", "--noconfirm", extra, output="installed extra 1-1\n")
        extra.unlink()
        self.bundle("core")
        self.bundle("left", "core")
        self.bundle("right", "core")
        self.bundle("editor", "left", "right")
        self.bundle("ui", "left", "right")
        self.bundle("printer", "core")
        self.bundle("plugin", "right")
        self.bundle("docs")
        names = ["core", "editor", "right", "ui", "left", "printer", "plugin", "docs"]
        self.install(*names, output="".join(f"installed {name} 1-1\n" for name in
                     ["core", "left", "right", "editor", "ui", "printer", "plugin", "docs"]))
        # Earlier blocked arguments take priority over docs when eligible.
        order = ["editor", "ui", "left", "printer", "plugin", "right", "core", "docs"]
        self.plan("-Rp", *names, output="".join(f"{name}-1-1\n" for name in order))
        self.lock.write_bytes(b"another writer")
        self.plan("-Rp", "--print-format=%n", *names, output="".join(f"{n}\n" for n in order))
        self.plan("-Rp", *names, "extra", reject=True)
        self.plan("-Rp", *names[:-1], "ui", reject=True)
        self.lock.unlink()
        self.call("-R", "--noconfirm", *names,
                  output="".join(f"removed {n} 1-1\n" for n in order))
        self.query("-Q", output="extra 1-1\n")

    def test_removal_dependents_and_cycles_block_the_entire_plan(self):
        self.bundle("base", version="1.10-2")
        self.bundle("reader", "base>=1.9")
        self.bundle("viewer", "base=1.10")
        self.bundle("free")
        self.install("reader", "viewer", "free",
                     output="installed base 1.10-2\ninstalled reader 1-1\n"
                            "installed viewer 1-1\ninstalled free 1-1\n")
        self.plan("-Rp", "base", reject=True)
        self.plan("-Rp", "free", "reader", "base", reject=True)
        self.plan("-Rp", "viewer", "reader", output="viewer-1-1\nreader-1-1\n")
        # The installed dependency graph can be edited independently.
        # A ready leaf must not be printed before a cycle is detected.
        desc = self.local / "base-1.10-2/desc"
        original = desc.read_bytes()
        desc.write_bytes(original.replace(b"%XOSFILE%", b"%DEPENDS%\nreader\n\n%XOSFILE%"))
        self.query("-Qqkk")
        self.plan("-Rp", "free", "base", "viewer", "reader", reject=True)
        desc.write_bytes(original)
        self.plan("-Rp", "free", "base", "viewer", "reader",
                  output="free-1-1\nviewer-1-1\nreader-1-1\nbase-1.10-2\n")

    def test_removal_validates_every_record_and_payload_before_printing(self):
        self.bundle("first")
        self.bundle("last", files=[("bin/a", b"tool", 0o755), ("bin/z", b"data", 0o644)])
        self.install("first", "last", output="installed first 1-1\ninstalled last 1-1\n")
        self.lock.write_bytes(b"foreign lock")
        record = self.local / "last-1-1"
        for path in (record / "desc", record / "files", self.bin / "z"):
            with self.subTest(path=path):
                original = path.read_bytes()
                path.write_bytes(original[:-1] + b"!")
                self.plan("-Rp", "last", reject=True)
                self.plan("-Rp", "first", "last", reject=True)
                path.write_bytes(original)
        (record / "depends").write_bytes(b"")
        self.plan("-Rp", "first", "last", reject=True)
        (record / "depends").unlink()
        (self.bin / "z").chmod(0o600)
        self.plan("-Rp", "first", "last", reject=True)
        (self.bin / "z").chmod(0o644)
        self.plan("-Rp", "first", "last", output="first-1-1\nlast-1-1\n")
        self.assertEqual(self.lock.read_bytes(), b"foreign lock")

    def test_removal_invalid_options_and_bad_later_names(self):
        self.bundle("old")
        self.install("old", output="installed old 1-1\n")
        for bad in ("missing", "old", "old=1", "../old", "", "x"*24):
            with self.subTest(name=bad):
                self.plan("-Rp", "old", bad, reject=True)
        for args in (("-Rp",), ("-Rpq", "old"), ("-Rp", "--needed", "old"),
                     ("-R", "--file", "old"), ("-R", "--print-format=%n", "old"),
                     ("-R", "--noconfirm", "--print-format=%n", "old"),
                     ("--remove", "--noconfirm", "--print", "old"),
                     ("-Rp", "--print-format=%n", "--print-format=%s", "old")):
            with self.subTest(args=args):
                self.plan(*args, reject=True)
        for fmt in ("", "%", "%x", "%n%", "%n\n%l", "x"*128):
            with self.subTest(fmt=fmt):
                self.plan("-Rp", "--print-format", fmt, "old", reject=True)
        with open("/dev/full", "wb") as full:
            self.plan("-Rp", "old", fail=True, stdout=full)
            self.plan("-Rp", "--print-format=%s", "old", fail=True, stdout=full)
        self.query("-Qqkk")

    def test_invalid_formats_and_unsupported_combinations(self):
        fresh = self.bundle("fresh")
        self.bundle("old")
        self.install("old", output="installed old 1-1\n")
        self.plan("-Rp", "old", output="old-1-1\n")
        for fmt in ("", "%", "%x", "%n%", "%n %10s", "%n\n%l", "\x7f", "\u00e9", "x"*128):
            with self.subTest(fmt=fmt):
                self.plan("-Sp", "--print-format", fmt, "fresh", reject=True)
                self.plan("-Up", "--print-format", fmt, fresh, reject=True)
        for args in (("-Sp",), ("-Spq", "fresh"), ("-Slp",), ("-Sip", "fresh"),
                     ("-Ssp", "fresh"), ("-S", "--file", "fresh"),
                     ("-S", "--print-format=%n", "fresh"), ("-Q", "--print", fresh),
                     ("-Sp", "--print-format=%n", "--print-format=%v", "fresh"),
                     ("-Qp", "--print-format=%n", fresh), ("-Rp", "--noconfirm", "old"),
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
