# SPDX-License-Identifier: GPL-3.0-only
"""Run python -B tests/pacman_rollback.py to exercise a late -R failure in WSL."""
from contextlib import ExitStack
import os
from pathlib import Path
import stat
import subprocess
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]

# Linked only into the failing test client. Allow the metadata and first two
# payloads to be unlinked for real, then deny removal of the third payload.
WRAPPER = r"""
#include <errno.h>
#include <string.h>
#include <unistd.h>
int __real_unlink(const char *);
int __wrap_unlink(const char *path) {
  const char suffix[] = "/bin/rb3";
  size_t n = strlen(path);
  if (n >= sizeof suffix && !strncmp(path, "/tmp/", 5) &&
      !strcmp(path + n - (sizeof suffix - 1), suffix)) {
    const char marker[] = "injected unlink rb3\n";
    write(2, marker, sizeof marker - 1);
    errno = EACCES;
    return -1;
  }
  return __real_unlink(path);
}
"""

FILES = [("bin/rb1", bytes(range(256)) * 17, 0o755), ("bin/rb2", b"two\0\n", 0o644),
         ("bin/rb3", b"three", 0o755), ("bin/rb4", b"four", 0o644)]


def build(out):
    from pacman_archive import META, package
    import build_pacman as pm  # pacman_archive puts scripts/ on sys.path.

    (out / "test.pkg.tar").write_bytes(package(META, *reversed(FILES)))
    # Only redirect the normal builder's output. Do not use or replace a
    # shared pacman.elf. Relink its exact objects with the test interposer.
    with patch.object(pm, "BUILD", out):
        pm.build()
    objects, = out.glob("obj_pacman_*")
    units = sorted(objects.glob("*.o"), key=lambda p: int(p.name.split("_")[0]))
    wrapper = out / "unlink.o"
    subprocess.run(["clang", "--target=i386-linux-gnu", "-march=i386", "-Oz",
                    "-ffreestanding", "-nostdlibinc", "-fno-pic", "-fno-stack-protector",
                    "-Wall", "-Wextra", "-Werror", "-I", ROOT / "libc/include",
                    "-x", "c", "-c", "-", "-o", wrapper], input=WRAPPER, text=True, check=True)
    subprocess.run([*pm.link_command(), "-m", "elf_i386", "-static", "--gc-sections",
                    "--fatal-warnings", "--image-base=0x100000", "-e", "_start",
                    "--wrap=unlink", "-o", out / "fault.elf", *units, wrapper], check=True)


def snapshot(root):
    # A rollback recreates inodes with fresh timestamps. Compare the complete
    # namespace, types, modes, link counts and bytes, including desc and files.
    result = {}
    for path in root.rglob("*"):
        st = path.lstat()
        data = path.read_bytes() if stat.S_ISREG(st.st_mode) else None
        result[path.relative_to(root)] = st.st_mode, st.st_nlink, data
    return result


def exercise(out):
    with TemporaryDirectory(dir="/tmp") as temp:
        root = Path(temp)
        for image in ("pacman.elf", "fault.elf"):
            (root / image).write_bytes((out / image).read_bytes())
            (root / image).chmod(0o700)
        (root / "bin").mkdir()
        (root / "db/local").mkdir(parents=True)
        (root / "conf").write_text("[options]\n")
        paths = ["-r", root, "-b", root / "db", "--config", root / "conf"]

        def run(image, args, status, stdout):
            p = subprocess.run([root / image, *args], cwd=root, capture_output=True,
                               stdin=subprocess.DEVNULL, text=True, timeout=10, umask=0o022)
            if p.returncode != status or p.stdout != stdout or (not status and p.stderr):
                raise AssertionError(p)
            if (root / "db/db.lck").exists():
                raise AssertionError("transaction lock left behind")
            return p.stderr

        empty = snapshot(root)
        run("pacman.elf", ["-U", "--noconfirm", *paths, out / "test.pkg.tar"], 0,
            "installed star-tool 1.2-3\n")
        for name, data, mode in FILES:
            path = root / name
            if path.read_bytes() != data or (path.stat().st_mode & 0o7777) != mode:
                raise AssertionError(f"bad initial payload: {name}")
        installed = snapshot(root)
        remove = ["-R", "--noconfirm", *paths, "star-tool"]
        records = [root / "db/local/star-tool-1.2-3" / key for key in ("desc", "files")]
        payloads = [root / name for name, _, _ in FILES]
        with ExitStack() as stack:
            # An open reference to each original inode proves which files
            # were deleted, independent of what the client reported.
            held = [stack.enter_context(p.open("rb")) for p in records + payloads]
            err = run("fault.elf", remove, 1, "")
            if (err.count("injected unlink rb3\n") != 1 or
                    "cannot remove all files for package" not in err):
                raise AssertionError(err)
            links = [os.fstat(f.fileno()).st_nlink for f in held]
            if links != [0, 0, 0, 0, 1, 1]:
                raise AssertionError(f"unexpected unlink sequence: {links}")
            if snapshot(root) != installed:
                raise AssertionError("rollback changed payloads or package metadata")
        run("pacman.elf", ["-Qql", *paths, "star-tool"], 0,
            "".join(f"{p}\n" for p in payloads))
        run("pacman.elf", remove, 0, "removed star-tool 1.2-3\n")
        if snapshot(root) != empty:
            raise AssertionError("unwrapped removal did not restore the empty tree")
        print("XILIANOS PACMAN LATE UNLINK ROLLBACK I386 PASS")


def main():
    (ROOT / "build").mkdir(exist_ok=True)
    with TemporaryDirectory(dir=ROOT / "build", prefix="obj_pmrollback_") as tmp:
        out = Path(tmp)
        build(out)
        if os.name == "nt":
            subprocess.run(["wsl.exe", "-d", "Ubuntu", "--cd", ROOT, "--exec", "python3", "-B",
                            "tests/pacman_rollback.py", "--guest", out.relative_to(ROOT).as_posix()],
                           check=True)
        else:
            exercise(out)


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--guest":
        exercise(ROOT / sys.argv[2])
    else:
        main()
