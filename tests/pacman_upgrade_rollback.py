# SPDX-License-Identifier: GPL-3.0-only
"""Run python -B tests/pacman_upgrade_rollback.py for late i386 -U and -S failures."""
from contextlib import ExitStack
from functools import partial
from hashlib import sha256
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

from pacman_rollback import ROOT, snapshot


# The failing clients wrap only the final payload or the new files record.
# Write a real prefix before reporting ENOSPC once. Forget a closed descriptor
# immediately, so its reuse during rollback can never trigger the injection.
WRAPPER = r"""
#include <errno.h>
#include <fcntl.h>
#include <stdarg.h>
#include <string.h>
#include <unistd.h>

#ifdef FAIL_DB
#define SUFFIX "/db/local/star-tool-2.0-1/files"
#define PREFIX 8u
#else
#define SUFFIX "/bin/z-new"
#define PREFIX 4096u
#endif
int __real_open(const char *, int, ...);
int __real_close(int);
int __real_unlink(const char *);
ssize_t __real_write(int, const void *, size_t);
static int watched = -1, fired;
static unsigned written, removed;
static const char *const originals[] = {
  "/db/local/star-tool-1.2-3/desc", "/db/local/star-tool-1.2-3/files",
  "/bin/main", "/bin/obsolete", "/bin/shared"
};
enum { ORIGINAL_COUNT = sizeof originals / sizeof *originals };

static int ends_with(const char *path, const char *suffix) {
  size_t n = strlen(path), len = strlen(suffix);
  return n >= len && !strcmp(path + n - len, suffix);
}

// Arm the fault only after actual, successful unlinks of every old file.
int __wrap_unlink(const char *path) {
  int rc = __real_unlink(path);
  if (!rc) {
    for (unsigned i = 0; i < ORIGINAL_COUNT; ++i)
      if (ends_with(path, originals[i])) removed |= 1u << i;
  }
  return rc;
}

int __wrap_open(const char *path, int flags, ...) {
  if (!(flags & O_CREAT)) return __real_open(path, flags);
  va_list args;
  va_start(args, flags);
  unsigned mode = va_arg(args, unsigned);
  va_end(args);
  int fd = __real_open(path, flags, mode);
  if (!fired && fd >= 0 && (flags & O_EXCL) && !strncmp(path, "/tmp/", 5) &&
      removed == (1u << ORIGINAL_COUNT) - 1 && ends_with(path, SUFFIX)) {
    watched = fd;
    written = 0;
  }
  return fd;
}

int __wrap_close(int fd) {
  if (fd == watched) watched = -1;
  return __real_close(fd);
}

ssize_t __wrap_write(int fd, const void *data, size_t n) {
  if (fd != watched || !n) return __real_write(fd, data, n);
  if (written < PREFIX) {
    if (n > PREFIX - written) n = PREFIX - written;
    ssize_t got = __real_write(fd, data, n);
    if (got > 0) written += got;
    return got;
  }
  const char marker[] = "injected ENOSPC " SUFFIX "\n";
  watched = -1;
  fired = 1;
  __real_write(2, marker, sizeof marker - 1);
  errno = ENOSPC;
  return -1;
}
"""

OLD = [("bin/main", bytes(range(256)) * 17, 0o755),
       ("bin/obsolete", b"old only", 0o644), ("bin/shared", b"old\0\n", 0o644)]
NEW = [("bin/added", b"new only", 0o644), ("bin/main", b"changed", 0o644),
       ("bin/shared", b"updated", 0o755), ("bin/z-new", b"late" * 1300, 0o755)]
CASES = [("payload", "/bin/z-new", "not enough free disk space"),
         ("database", "/db/local/star-tool-2.0-1/files", "could not update database")]


def build(out):
    from pacman_archive import member, package
    import build_pacman as pm
    import prepare_pacman

    def meta(name, version, dep=""):
        info = f"pkgname = {name}\npkgver = {version}\narch = i386\n"
        if dep:
            info += f"depend = {dep}\n"
        return ".PKGINFO", info.encode(), 0o644

    (out / "base.pkg.tar").write_bytes(package(meta("base", "2.1-1"), ("bin/base", b"base")))
    old = package(meta("star-tool", "1.2-3", "base>=1"), *reversed(OLD))
    new = package(meta("star-tool", "2.0-1", "base>=2"), *reversed(NEW))
    (out / "old.pkg.tar").write_bytes(old)
    (out / "new.pkg.tar.gz").write_bytes(member(new))

    # Reuse pinned input archives when present. Stage sources, objects and
    # all three ELF images exclusively in this test's temporary directory.
    pacman = pm.BUILD / prepare_pacman.ARCHIVE
    tinf = pm.BUILD / pm.prepare_tinf.CACHE
    prepare = partial(pm.prepare_tinf.prepare, out, tinf if tinf.exists() else None)
    with patch.object(pm, "BUILD", out), patch.object(prepare_pacman, "BUILD", out), \
            patch.object(pm.prepare_tinf, "prepare", prepare):
        pm.build(pacman if pacman.exists() else None)

    print("pacman.elf SHA256", sha256((out / "pacman.elf").read_bytes()).hexdigest(), flush=True)
    objects, = out.glob("obj_pacman_*")
    units = sorted(objects.glob("*.o"), key=lambda p: int(p.name.split("_")[0]))
    for label, _, _ in CASES:
        wrapper = out / (label + ".o")
        define = ["-DFAIL_DB"] if label == "database" else []
        subprocess.run(["clang", "--target=i386-linux-gnu", "-march=i386", "-Oz",
                        "-ffreestanding", "-nostdlibinc", "-fno-pic", "-fno-stack-protector",
                        "-Wall", "-Wextra", "-Werror", "-I", ROOT / "libc/include",
                        *define, "-x", "c", "-c", "-", "-o", wrapper],
                       input=WRAPPER, text=True, check=True)
        subprocess.run([*pm.link_command(), "-m", "elf_i386", "-static", "--gc-sections",
                        "--fatal-warnings", "--image-base=0x100000", "-e", "_start",
                        "--wrap=open", "--wrap=write", "--wrap=close", "--wrap=unlink",
                        "-o", out / (label + ".elf"), *units, wrapper], check=True)


def exercise(out):
    for operation in ("-U", "-S"):
        exercise_upgrade(out, operation)
    print("XILIANOS PACMAN UPGRADE ROLLBACK I386 PASS")


def exercise_upgrade(out, operation):
    with TemporaryDirectory(dir="/tmp") as tmp:
        root = Path(tmp)
        for image in out.glob("*.elf"):
            (root / image.name).write_bytes(image.read_bytes())
            (root / image.name).chmod(0o700)
        (root / "bin").mkdir()
        local = root / "db/local"
        local.mkdir(parents=True)
        (root / "conf").write_text("[options]\n")
        upgrade = out / "new.pkg.tar.gz"
        if operation == "-S":
            (root / "repo").mkdir()
            (root / "repo/replacement.pkg.tar.gz").write_bytes(upgrade.read_bytes())
            upgrade = "star-tool"
        paths = ["-r", root, "-b", root / "db", "--config", root / "conf"]

        def run(cmd, arg, expected, client="pacman"):
            opts = ["--noconfirm"] if cmd in ("-S", "-U", "-R") else []
            if cmd == "-S":
                opts.append("--needed")
            p = subprocess.run([root / (client + ".elf"), cmd, *opts, *paths, arg],
                               cwd=root, capture_output=True, text=True, timeout=10,
                               stdin=subprocess.DEVNULL, umask=0o022)
            failure = client != "pacman"
            if p.returncode != int(failure) or p.stdout != expected or (not failure and p.stderr):
                raise AssertionError(p)
            if (root / "db/db.lck").exists():
                raise AssertionError("transaction lock left behind")
            return p.stderr

        def verify(version, members, dep):
            run("-Q", "star-tool", f"star-tool {version}\n")
            run("-Qql", "star-tool", "".join(f"{root / name}\n" for name, _, _ in members))
            record = local / ("star-tool-" + version)
            if f"%DEPENDS%\n{dep}\n\n" not in (record / "desc").read_text():
                raise AssertionError("wrong dependency record")
            for name, data, mode in members:
                path = root / name
                if path.read_bytes() != data or path.stat().st_mode & 0o7777 != mode:
                    raise AssertionError(f"wrong installed file {name}")

        empty = snapshot(root)
        run("-U", out / "base.pkg.tar", "installed base 2.1-1\n")
        run("-U", out / "old.pkg.tar", "installed star-tool 1.2-3\n")
        verify("1.2-3", OLD, "base>=1")
        installed = snapshot(root)
        records = [local / "star-tool-1.2-3" / name for name in ("desc", "files")]
        payloads = [root / name for name, _, _ in OLD]
        for label, suffix, diagnostic in CASES:
            with ExitStack() as stack:
                # Keeping references alive prevents inode reuse. A zero link
                # count proves each old file was actually removed and restored.
                held = [stack.enter_context(path.open("rb")) for path in records + payloads]
                err = run(operation, upgrade, "", label)
                if err.count(f"injected ENOSPC {suffix}\n") != 1 or diagnostic not in err:
                    raise AssertionError(err)
                links = [os.fstat(f.fileno()).st_nlink for f in held]
                if any(links):
                    raise AssertionError(f"{label}: original links survived {links}")
                if snapshot(root) != installed:
                    raise AssertionError(f"{label}: rollback changed the installed tree")
            verify("1.2-3", OLD, "base>=1")
            print(f"{operation} rollback after ENOSPC in {suffix} OK")

        # No injection: the very same package must upgrade and uninstall cleanly.
        run(operation, upgrade, "upgraded star-tool 2.0-1\n")
        verify("2.0-1", NEW, "base>=2")
        if (root / "bin/obsolete").exists() or (local / "star-tool-1.2-3").exists():
            raise AssertionError("obsolete package entry or payload survived")
        run("-R", "star-tool", "removed star-tool 2.0-1\n")
        run("-R", "base", "removed base 2.1-1\n")
        if snapshot(root) != empty:
            raise AssertionError("unwrapped upgrade/removal left changes")


def main():
    (ROOT / "build").mkdir(exist_ok=True)
    with TemporaryDirectory(dir=ROOT / "build", prefix="obj_pmupgrade_") as tmp:
        out = Path(tmp)
        build(out)
        if os.name == "nt":
            subprocess.run(["wsl.exe", "-d", "Ubuntu", "--cd", ROOT, "--exec", "python3", "-B",
                            "tests/pacman_upgrade_rollback.py", "--guest",
                            out.relative_to(ROOT).as_posix()],
                           check=True)
        else:
            exercise(out)


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--guest":
        exercise(ROOT / sys.argv[2])
    else:
        main()
