# SPDX-License-Identifier: GPL-3.0-only
"""Exercise transaction allocation and late -R and -Rs failures."""
from contextlib import ExitStack
from functools import partial
from hashlib import sha256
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
  int rc = __real_unlink(path);
  if (!rc) {
    write(2, path, n);
    write(2, "\n", 1);
  }
  return rc;
}
"""

# Fail only a transaction object allocation inside the real libalpm init.
# A NOLOCK preview and a writer have opposite lock cleanup obligations.
ALLOC_FAULT = r"""
#include <errno.h>
#include <stdlib.h>
#include <unistd.h>
#include "trans.h"

static int armed;
__typeof__(alpm_trans_init) __real_alpm_trans_init;
__typeof__(calloc) __real_calloc;

int __wrap_alpm_trans_init(pmtransflag_t flags, alpm_trans_cb_event event,
                           alpm_trans_cb_conv conv, alpm_trans_cb_progress progress) {
  armed = 1;
  int result = __real_alpm_trans_init(flags, event, conv, progress);
  armed = 0;
  return result;
}

void *__wrap_calloc(size_t count, size_t size) {
  if (armed && count == 1 && size == sizeof(pmtrans_t)) {
    const char marker[] = "injected ENOMEM pmtrans_t\n";
    armed = 0;
    write(2, marker, sizeof marker - 1);
    errno = ENOMEM;
    return NULL;
  }
  return __real_calloc(count, size);
}
"""

# Fail the second append within upstream _alpm_recursedeps, after one
# dependency has already been selected. Match alpm_list_add's non-NULL
# failure convention exactly. Neither a preview nor commit may use the prefix.
APPEND_FAULT = r"""
#include <errno.h>
#include <unistd.h>
#include "deps.h"

static int remaining;
__typeof__(_alpm_recursedeps) __real__alpm_recursedeps;
__typeof__(alpm_list_add) __real_alpm_list_add;

void __wrap__alpm_recursedeps(pmdb_t *db, alpm_list_t *targets, int include_explicit) {
  remaining = 2;
  __real__alpm_recursedeps(db, targets, include_explicit);
  remaining = 0;
}

alpm_list_t *__wrap_alpm_list_add(alpm_list_t *list, void *data) {
  if (remaining && !--remaining) {
    const char marker[] = "injected ENOMEM recursive append\n";
    write(2, marker, sizeof marker - 1);
    errno = ENOMEM;
    return list;
  }
  return __real_alpm_list_add(list, data);
}
"""

FILES = [("bin/rb1", bytes(range(256)) * 17, 0o755), ("bin/rb2", b"two\0\n", 0o644),
         ("bin/rb3", b"three", 0o755), ("bin/rb4", b"four", 0o644)]
CONSUMERS = [("reader", "star-tool>=1.2-3", 0o755), ("panel", "reader=1-1", 0o644)]


def build(out):
    from pacman_archive import META, package
    import build_pacman as pm  # pacman_archive puts scripts/ on sys.path.
    import prepare_pacman

    (out / "test.pkg.tar").write_bytes(package(META, *reversed(FILES)))
    for name, dep, mode in CONSUMERS:
        info = f"pkgname = {name}\npkgver = 1-1\narch = i386\ndepend = {dep}\n"
        payload = ("bin/" + name, name.encode() + b"\0data\n", mode)
        (out / (name + ".pkg.tar")).write_bytes(package((".PKGINFO", info.encode()), payload))
    # Share only the pinned input archives. Extract, compile and relink
    # the test interposer entirely inside the private build directory.
    pacman = pm.BUILD / prepare_pacman.ARCHIVE
    tinf = pm.BUILD / pm.prepare_tinf.CACHE
    prepare = partial(pm.prepare_tinf.prepare, out, tinf if tinf.exists() else None)
    with patch.object(pm, "BUILD", out), patch.object(prepare_pacman, "BUILD", out), \
            patch.object(pm.prepare_tinf, "prepare", prepare):
        pm.build(pacman if pacman.exists() else None)
    print("pacman.elf SHA256", sha256((out / "pacman.elf").read_bytes()).hexdigest(), flush=True)
    objects, = out.glob("obj_pacman_*")
    units = sorted(objects.glob("*.o"), key=lambda p: int(p.name.split("_")[0]))
    for name, source, wraps in (("fault", WRAPPER, ["unlink"]),
                                ("append", APPEND_FAULT, ["_alpm_recursedeps", "alpm_list_add"]),
                                ("alloc", ALLOC_FAULT, ["alpm_trans_init", "calloc"])):
        wrapper = out / (name + ".o")
        subprocess.run(["clang", "--target=i386-linux-gnu", "-march=i386", "-Oz",
                        "-ffreestanding", "-nostdlibinc", "-fno-pic", "-fno-stack-protector",
                        "-Wall", "-Wextra", "-Werror", "-I", ROOT / "ports/pacman/include",
                        "-I", ROOT / "libc/include",
                        "-I", out / prepare_pacman.RELEASE / "lib/libalpm",
                        "-x", "c", "-c", "-", "-o", wrapper], input=source, text=True, check=True)
        subprocess.run([*pm.link_command(), "-m", "elf_i386", "-static", "--gc-sections",
                        "--fatal-warnings", "--image-base=0x100000", "-e", "_start",
                        *["--wrap=" + sym for sym in wraps], "-o", out / (name + ".elf"),
                        *units, wrapper], check=True)


def snapshot(root):
    # A rollback recreates inodes with fresh timestamps. Compare the complete
    # namespace, types, modes, link counts and bytes, including desc and files.
    result = {}
    for path in root.rglob("*"):
        st = path.lstat()
        data = path.read_bytes() if stat.S_ISREG(st.st_mode) else None
        result[path.relative_to(root)] = st.st_mode, st.st_nlink, data
    return result


def check_allocation(out):
    with TemporaryDirectory(dir="/tmp") as temp:
        root = Path(temp)
        for directory in "bin", "db/local", "repo":
            (root / directory).mkdir(parents=True)
        conf = root / "conf"
        conf.write_text("[options]\n")
        (root / "repo/test.pkg.tar").write_bytes((out / "test.pkg.tar").read_bytes())
        binary = root / "alloc"
        binary.write_bytes((out / "alloc.elf").read_bytes())
        binary.chmod(0o700)
        lock = root / "db/db.lck"
        for flags in (["-Sp"], ["-S", "--noconfirm"], ["-Rp"], ["-R", "--noconfirm"],
                      ["-Rsp"], ["-Rs", "--noconfirm"], ["-Up"], ["-U", "--noconfirm"]):
            preview = "--noconfirm" not in flags
            if preview:
                lock.write_bytes(b"other writer")
                inode = lock.stat().st_ino
            before = snapshot(root)
            p = subprocess.run([binary, *flags, "-r", root, "--config", conf, "star-tool"],
                               cwd=root, capture_output=True, stdin=subprocess.DEVNULL, timeout=10)
            if (p.returncode != 1 or p.stdout or p.stderr.count(b"injected ENOMEM pmtrans_t\n") != 1
                    or b"failed to init transaction (out of memory!)" not in p.stderr):
                raise AssertionError(p)
            if snapshot(root) != before:
                raise AssertionError("unexpected lock or file change after transaction allocation failure")
            if preview:
                if lock.stat().st_ino != inode:
                    raise AssertionError("preview replaced the existing lock")
                lock.unlink()


def exercise(out):
    check_allocation(out)
    print("XILIANOS PACMAN NOLOCK AND WRITER ENOMEM I386 PASS")
    check_removal(out, [])
    print("XILIANOS PACMAN LATE UNLINK ROLLBACK I386 PASS")
    check_removal(out, CONSUMERS)
    print("XILIANOS PACMAN MULTI-REMOVE ROLLBACK I386 PASS")
    check_removal(out, CONSUMERS, recursive=True)
    print("XILIANOS PACMAN RECURSIVE APPEND AND UNLINK ROLLBACK I386 PASS")


def check_removal(out, consumers, recursive=False):
    with TemporaryDirectory(dir="/tmp") as temp:
        root = Path(temp)
        for image in ("pacman.elf", "fault.elf", "append.elf"):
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
        # Request the provider first. Both consumers must be gone before
        # the provider's third payload triggers the fault.
        remove = ["-R", "--noconfirm", *paths, "star-tool"]
        success = "removed star-tool 1.2-3\n"
        earlier = []
        for name, _, mode in consumers:
            run("pacman.elf", ["-U", "--noconfirm", *paths, out / (name + ".pkg.tar")],
                0, f"installed {name} 1-1\n")
            directory = root / "db/local" / (name + "-1-1")
            payload = root / "bin" / name
            if (payload.read_bytes() != name.encode() + b"\0data\n" or
                    (payload.stat().st_mode & 0o7777) != mode):
                raise AssertionError(f"bad consumer payload: {name}")
            earlier.extend([directory / "desc", directory / "files", payload])
            remove.append(name)
            success = f"removed {name} 1-1\n" + success
        if recursive:
            for name in ("star-tool", "reader"):
                run("pacman.elf", ["-D", "--noconfirm", "--asdeps", *paths, name], 0,
                    f"{name}: install reason has been set to 'installed as dependency'\n")
            remove = ["-Rs", "--noconfirm", *paths, "panel"]
        installed = snapshot(root)
        if recursive:
            preview = ["-Rsp", *paths, "panel"]
            run("pacman.elf", preview, 0, "panel-1-1\nreader-1-1\nstar-tool-1.2-3\n")
            for operation in (preview, remove):
                err = run("append.elf", operation, 1, "")
                if (err.count("injected ENOMEM recursive append\n") != 1 or
                        "failed to prepare transaction (out of memory!)" not in err):
                    raise AssertionError(err)
                if snapshot(root) != installed:
                    raise AssertionError("recursive append failure changed package tree")
        records = [root / "db/local/star-tool-1.2-3" / key for key in ("desc", "files")]
        payloads = [root / name for name, _, _ in FILES]
        with ExitStack() as stack:
            # An open reference to each original inode proves which files
            # were deleted, independent of what the client reported.
            held = [stack.enter_context(p.open("rb")) for p in records + payloads]
            dependents = [stack.enter_context(p.open("rb")) for p in earlier]
            err = run("fault.elf", remove, 1, "")
            if (err.count("injected unlink rb3\n") != 1 or
                    "cannot remove all files for package" not in err):
                raise AssertionError(err)
            links = [os.fstat(f.fileno()).st_nlink for f in held]
            if links != [0, 0, 0, 0, 1, 1]:
                raise AssertionError(f"unexpected unlink sequence: {links}")
            # A zero link count proves deletion. The wrapper trace proves
            # it happened before the fault, not while undoing the failure.
            trace = [Path(p) for p in err.partition("injected unlink rb3\n")[0].splitlines()]
            if any(path not in trace for path in earlier):
                raise AssertionError(f"consumer removed too late: {trace}")
            # check_restore_mode removes its private probe before any payload.
            order = [root / "bin/.pm-mode"]
            order.extend(root / "bin" / name for name, _, _ in reversed(consumers))
            if [p for p in trace if p.parent == root / "bin"] != order + payloads[:2]:
                raise AssertionError(f"wrong payload unlink order: {trace}")
            for original in dependents:
                if os.fstat(original.fileno()).st_nlink:
                    raise AssertionError(f"consumer survived fault: {original.name}")
            if snapshot(root) != installed:
                raise AssertionError("rollback changed payloads or package metadata")
        run("pacman.elf", ["-Qql", *paths, "star-tool"], 0,
            "".join(f"{p}\n" for p in payloads))
        run("pacman.elf", ["-Qqkk", *paths], 0, "")
        run("pacman.elf", remove, 0, success)
        if snapshot(root) != empty:
            raise AssertionError("unwrapped removal did not restore the empty tree")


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
