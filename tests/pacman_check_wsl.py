# SPDX-License-Identifier: GPL-3.0-only
"""Verify the production i386 pacman's read-only -Qkk fingerprint checks in WSL."""
import os
import unittest

from pacman_archive import PAYLOAD_LIMIT
from pacman_dbops_wsl import fingerprint
import pacman_search_wsl as search
import pacman_sync_wsl as sync


DATA = bytes(range(256)) * 4 + b"\0end"
TOOLS = [("bin/tool", b"test tool\n", 0o755), ("bin/data", DATA, 0o644)]
CLEAN = "tools: 2 total files, 0 altered files\n"
ALTERED = "tools: 2 total files, 1 altered file\n"
BAD_RECORD = "error: tools: cannot read file fingerprints"


class Fingerprints(unittest.TestCase):
    # Check status, both output streams, content, links, inode identity and
    # directory change times on every query, even if it is expected to fail.
    setUp = sync.OfflineSync.setUp
    snapshot = search.RepositoryQueries.snapshot
    query = search.RepositoryQueries.query

    def install(self):
        sync.OfflineSync.bundle(self, "core", gzip=True)
        sync.OfflineSync.bundle(self, "tools", "core>=1", files=TOOLS)
        sync.OfflineSync.call(self, "-S", "--noconfirm", "tools",
                              output="installed core 1-1\ninstalled tools 1-1\n")
        self.lock.write_bytes(b"another transaction")
        self.data = self.bin / "data"
        self.tool = self.bin / "tool"
        self.desc = self.local / "tools-1-1/desc"
        self.files = self.local / "tools-1-1/files"

    def changed(self, path, reason):
        self.query("-Qkk", "tools", output=ALTERED, error=f"warning: tools: {path} ({reason})")
        self.query("-Qqkk", "tools", fail=True, output=f"tools {path}\n")

    def test_locked_real_single_and_multi(self):
        self.install()
        core = "core: 1 total file, 0 altered files\n"
        self.query("-Qkk", output=core + CLEAN)
        self.query("--query", "--check", "--check", "tools", "core", "tools",
                   output=CLEAN + core + CLEAN)
        self.query("--query", "--quiet", "--check", "--check")
        self.query("-Qkk", "tools", "unknown", "core", output=CLEAN + core,
                   error='error: package "unknown" not found')
        self.query("-Qlk", "core", output=f"core {self.bin}/core\ncore: 1 total file, 0 missing files\n")
        # The legacy single-file marker has no filename. Read it from FILES.
        path = self.bin / "core"
        path.write_bytes(b"core 1-2")
        self.query("-Qkk", "core", output="core: 1 total file, 1 altered file\n",
                   error=f"warning: core: {path} (checksum mismatch)")

    def test_content_size_mode_and_missing(self):
        self.install()
        # Binary data crosses read boundaries. Preserve length, mode and
        # timestamps so the check must examine the last byte.
        st = self.data.stat()
        self.data.write_bytes(DATA[:-1] + b"!")
        os.utime(self.data, ns=(st.st_atime_ns, st.st_mtime_ns))
        self.query("-Qk", "tools", output="tools: 2 total files, 0 missing files\n")
        self.changed(self.data, "checksum mismatch")
        for altered in (DATA + b"!", DATA[:-1], b""):
            with self.subTest(length=len(altered)):
                self.data.write_bytes(altered)
                self.changed(self.data, "size mismatch")
        self.data.write_bytes(DATA)
        self.tool.chmod(0o1755)
        self.changed(self.tool, "mode mismatch")
        self.tool.chmod(0o644)
        self.query("-Qqk", "tools")
        self.changed(self.tool, "mode mismatch")
        self.tool.unlink()
        self.changed(self.tool, "missing or inaccessible")
        self.data.unlink()
        self.query("-Qkk", "tools", output="tools: 2 total files, 2 altered files\n",
                   error=f"warning: tools: {self.data} (missing or inaccessible)\n"
                         f"warning: tools: {self.tool} (missing or inaccessible)")
        self.query("-Qkkq", "tools", "tools", fail=True,
                   output=f"tools {self.data}\ntools {self.tool}\n" * 2)

    def test_leaf_type_and_aliases(self):
        self.install()
        alias = self.root / "copy"
        os.link(self.tool, alias)
        self.changed(self.tool, "unsafe file")
        self.tool.unlink()
        self.tool.symlink_to(alias)
        self.query("-Qqk", "tools")
        self.changed(self.tool, "unsafe file")
        self.tool.unlink()
        self.tool.mkdir()
        self.changed(self.tool, "unsafe file")

    def test_symlinked_parent_and_metadata_aliases(self):
        self.install()
        saved = self.bin.rename(self.root / "original")
        # Following the alias would see the expected bytes and give a false pass.
        self.bin.symlink_to(saved)
        self.query("-Qkk", "tools", output="tools: 2 total files, 2 altered files\n",
                   error=f"warning: tools: {self.data} (unsafe file)\n"
                         f"warning: tools: {self.tool} (unsafe file)")
        self.bin.unlink()
        saved.rename(self.bin)
        for path in self.desc, self.files:
            with self.subTest(record=path.name):
                saved = path.rename(self.root / "saved")
                self.query("-Qkk", "tools", error=BAD_RECORD)
                path.symlink_to(saved)
                self.query("-Qkk", "tools", error=BAD_RECORD)
                path.unlink()
                os.link(saved, path)
                self.query("-Qqkk", "tools", error=BAD_RECORD)
                saved.unlink()
        self.query("-Qkk", "tools", output=CLEAN)

    def test_expected_fingerprint_and_path_agreement(self):
        self.install()
        desc = self.desc.read_bytes()
        files = self.files.read_bytes()
        row = f"{len(DATA)} 420 {fingerprint(DATA)} bin/data\n".encode()
        self.assertEqual(desc.count(row), 1)
        other = row.replace(str(fingerprint(DATA)).encode(), str(fingerprint(DATA) ^ 1).encode())
        self.desc.write_bytes(desc.replace(row, other))
        self.changed(self.data, "checksum mismatch")
        for bad in (desc.replace(b"bin/data", b"bin/alias"), desc.replace(row, b""),
                    desc.replace(b"bin/tool", b"bin/data"), desc.replace(b"bin/data", b"../other"),
                    desc.replace(b"%XOSFILES%", b"%XOSFILE%"), desc[:-1], desc + b"junk\n",
                    desc.replace(row, b"1028 420 4294967296 bin/data\n")):
            with self.subTest(record=bad):
                self.desc.write_bytes(bad)
                self.query("-Qkk", "tools", error=BAD_RECORD)
        self.desc.write_bytes(desc)
        for bad in (b"bin/app", b"bin/tool", b"../other", b"/bin/data", b"bin/./data"):
            with self.subTest(path=bad):
                self.files.write_bytes(files.replace(b"bin/data", bad))
                self.query("-Qqkk", "tools", error=BAD_RECORD)
        self.files.write_bytes(files)
        self.query("-Qkk", "tools", output=CLEAN)

    def test_markerless_record(self):
        self.install()
        sync.local_record(self.local, "pacman", "3.5.4-1", ["bin/pacman"])
        (self.bin / "pacman").write_bytes(self.binary.read_bytes())
        self.query("-Qqk", "pacman")
        message = "error: pacman: no file fingerprints"
        self.query("-Qkk", "pacman", "tools", output=CLEAN, error=message)
        self.query("-Qqkk", "pacman", error=message)

    def bootstrap(self):
        image = self.binary.read_bytes()
        staged = self.bin / "pacman"
        staged.write_bytes(image)
        staged.chmod(0o755)
        self.conf.chmod(0o644)
        record = sync.local_record(self.local, "pacman", "3.5.4-1", ["bin/pacman", "pm.conf"])
        desc = record / "desc"
        with desc.open("a", encoding="ascii") as f:
            f.write(f"%XOSBOOT%\n{len(image)} 493 {fingerprint(image)} bin/pacman\n"
                    f"10 420 {fingerprint(self.conf.read_bytes())} pm.conf\n\n")
        return staged, desc, record / "files"

    def test_production_elf_self_check(self):
        staged, _, _ = self.bootstrap()
        original = self.binary
        self.binary = staged
        self.lock.write_bytes(b"another transaction")
        self.query("-Qkk", "pacman", output="pacman: 2 total files, 0 altered files\n")
        self.query("-Qqkk")
        self.query("-Qi", "pacman", output="Name           : pacman\nVersion        : 3.5.4-1\n"
                   "Depends On     : None\nRequired By    : None\n\n")
        # Use the original executable to check a damaged staged copy.
        self.binary = original
        image = staged.read_bytes()
        staged.write_bytes(image[:-1] + bytes([image[-1] ^ 1]))
        self.query("-Qqkk", "pacman", fail=True, output=f"pacman {staged}\n")
        staged.write_bytes(image)
        self.conf.write_bytes(b"# comment\n")
        self.query("-Qkk", "pacman", output="pacman: 2 total files, 1 altered file\n",
                   error=f"warning: pacman: {self.conf} (checksum mismatch)")

    def test_boot_marker_shape_and_limits(self):
        staged, desc, files = self.bootstrap()
        header, marker = desc.read_text().split("%XOSBOOT%\n")
        binary, config, _ = marker.splitlines(keepends=True)
        names = files.read_text()
        error = "error: pacman: cannot read file fingerprints"
        for body in (config + binary + "\n", binary + "\n", marker[:-1], marker + "junk\n",
                     binary + config * 2 + "\n", marker.replace(" 493 ", " 420 "),
                     marker.replace(" 420 ", " 493 "), marker.replace("10 420 ", "11 420 "),
                     "0 " + marker.split(" ", 1)[1], "3145729 " + marker.split(" ", 1)[1]):
            with self.subTest(body=body):
                desc.write_text(header + "%XOSBOOT%\n" + body)
                self.query("-Qkk", "pacman", error=error)
        desc.write_text(header + "%DEPENDS%\nother\n\n%XOSBOOT%\n" + marker)
        self.query("-Qkk", "pacman", error=error)
        desc.write_text(header + "%XOSBOOT%\n" + marker)
        for listing in ("pm.conf\nbin/pacman", "bin/pacman", "bin/pacman\npm.conf\nbin/more"):
            files.write_text(f"%FILES%\n{listing}\n\n")
            self.query("-Qkk", "pacman", error=error)
        for old, new in (("bin/pacman", "bin/app"), ("pm.conf", "bin/config")):
            files.write_text(names.replace(old, new))
            desc.write_text(header + "%XOSBOOT%\n" + marker.replace(old, new))
            self.query("-Qkk", "pacman", error=error)
        files.write_text(names)
        for size in (1, 3145728):
            payload = b"x" * size
            staged.write_bytes(payload)
            desc.write_text(header + f"%XOSBOOT%\n{size} 493 {fingerprint(payload)} bin/pacman\n"
                            + config + "\n")
            self.query("-Qqkk", "pacman")

    def test_boot_exception_is_scoped(self):
        for name, version in (("impostor", "3.5.4-1"), ("pacman", "3.5.4-2")):
            entry = sync.local_record(self.local, name, version, ["bin/pacman", "pm.conf"])
            with (entry / "desc").open("a", encoding="ascii") as f:
                f.write("%XOSBOOT%\n100 493 1 bin/pacman\n10 420 2 pm.conf\n\n")
            self.query("-Qkk", name, error=f"error: {name}: cannot read file fingerprints")
        # The ordinary markers still have their own size and path restrictions.
        for name, path, size in (("binary", "bin/pacman", 100), ("conf", "pm.conf", 10),
                                 ("large", "bin/tool", PAYLOAD_LIMIT + 1)):
            entry = sync.local_record(self.local, name, "1-1", [path])
            with (entry / "desc").open("a", encoding="ascii") as f:
                f.write(f"%XOSFILE%\n{size} 493 1\n\n")
            self.query("-Qkk", name, error=f"error: {name}: cannot read file fingerprints")
        for name, path, size in (("mixed", "bin/pacman", 100), ("etc", "pm.conf", 10),
                                 ("combined", "bin/tool", PAYLOAD_LIMIT)):
            entry = sync.local_record(self.local, name, "1-1", ["bin/a", path])
            with (entry / "desc").open("a", encoding="ascii") as f:
                f.write(f"%XOSFILES%\n1 493 1 bin/a\n{size} 420 2 {path}\n\n")
            self.query("-Qkk", name, error=f"error: {name}: cannot read file fingerprints")

    def test_limit_and_late_byte(self):
        files = [(f"bin/file{i}", bytes([i]) * (PAYLOAD_LIMIT // 8), 0o644) for i in reversed(range(8))]
        archive = sync.OfflineSync.bundle(self, "large", files=files, gzip=True)
        sync.OfflineSync.call(self, "-U", "--noconfirm", archive, output="installed large 1-1\n")
        self.query("-Qkk", output="large: 8 total files, 0 altered files\n")
        last = self.bin / "file7"
        last.write_bytes(last.read_bytes()[:-1] + b"\0")
        self.query("-Qqkk", output=f"large {last}\n", fail=True)

    def test_option_conflicts_and_output_failures(self):
        self.install()
        for op in "-Qkkk", "-Qkkl", "-Qkki", "-Qkko", "-Q" + "k" * 65536:
            with self.subTest(length=len(op), prefix=op[:8]):
                self.query(op, "tools", error="error: invalid option: conflicting local query flags")
        with open("/dev/full", "wb") as full:
            self.query("-Qkk", "tools", fail=True, stdout=full)


if __name__ == "__main__":
    unittest.main()
