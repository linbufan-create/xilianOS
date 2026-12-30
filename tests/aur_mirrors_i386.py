# SPDX-License-Identifier: GPL-3.0-only
"""A single i386 process fetches two distinct pinned packages over COM2."""
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
import tempfile
from unittest.mock import patch

from aur_network_i386 import ROOT, TCP, mirror, serving
from boot_i386 import IMAGE, boot
from uart_elf import cases, packets, transfer


def snapshot(work, base, path, content):
    repo = work / base
    repo.mkdir()
    info = (f"pkgbase = {base}\npkgver = 1\npkgrel = 1\npkgdesc = Test {base}\n"
            f"arch = any\nlicense = MIT\nsource = {path}\nsha256sums = {sha256(content).hexdigest()}\n"
            f"pkgname = {base}\n")
    (repo / ".SRCINFO").write_bytes(info.encode("ascii"))
    (repo / path).write_bytes(content)
    return mirror.prepare(base, "192.168.1.8", 8080, repo)


def reject(work, mirrors):
    try:
        mirror.client_sources(work, mirrors)
    except ValueError:
        assert not (work / "aur_pins.h").exists()
        assert not (work / "public").exists()
    else:
        raise AssertionError("invalid mirror selected")


def check_inputs(work, directories):
    app, dep = directories
    reject(work, [app, app])
    reject(work, [dep] * 13)
    path = dep / "manifest.json"
    saved = path.read_bytes()
    for field, value in (("base", "../dep"), ("metadata_bytes", 0), ("archive_bytes", -1),
                         ("mirror", "8.8.8.8:8080"), ("mirror", "192.168.1.8:8080\r\nAT"),
                         ("version", "2-1"), ("sha256", "00" * 32)):
        path.write_text(json.dumps({**json.loads(saved), field: value}), encoding="ascii")
        reject(work, directories)
    path.write_bytes(saved)
    payload = app / "public/demo.bin"
    saved = payload.read_bytes()
    payload.write_bytes(saved[:-1] + bytes([saved[-1] ^ 1]))
    reject(work, directories)
    payload.write_bytes(saved)


def exercise(work):
    dirs = [snapshot(work, "demo", "demo.c", b"int main(void){return 0;}\n"),
            snapshot(work, "libanswer", "api.h", b"#define ANSWER 42\n")]
    check_inputs(work, dirs)
    sources = mirror.client_sources(work, dirs)
    main = work / "probe.c"
    main.write_text("""#include <fcntl.h>
#include <unistd.h>
#include <string.h>

int xaur_fetch(const char *);
int xaur_cache_valid(const char *);

static int change(const char *path, int flags) {
  int fd = open(path, O_WRONLY | flags);
  return fd >= 0 && write(fd, "X", 1) == 1 && !close(fd);
}

int main(int argc, char **argv) {
  if (!xaur_cache_valid("unlisted")) return 8;
  if (argc == 2) {
    if (!xaur_cache_valid("demo") || !xaur_cache_valid("libanswer")) return 10;
    int append = !strcmp(argv[1], "append");
    if (!change("/ram/aur/demo/src.tar.gz", append ? O_APPEND : 0) ||
        !change("/ram/aur/libanswer/.SRCINFO", append ? O_APPEND : O_TRUNC)) return 11;
    if (xaur_cache_valid("demo") || xaur_cache_valid("libanswer")) return 12;
    return 0;
  }
  if (!xaur_fetch("unlisted")) return 9;
  int result = xaur_fetch("demo") ? 1 : 0;
  return result | (xaur_fetch("libanswer") ? 2 : 0);
}
""", encoding="ascii")
    image = work / "multi.elf"
    subprocess.run([sys.executable, "-B", ROOT / "scripts/xos_cc.py", "-Werror", "-I", work,
                    "-o", image, main, *sources], check=True)
    elf = image.read_bytes()
    names = ["demo", "libanswer"]
    assert sorted(p.name for p in (work / "public").iterdir()) == [name + ".bin" for name in names]
    for name, directory in zip(names, dirs):
        record = mirror.checked_pin(directory)
        path = Path("public", name + ".bin")
        data = (work / path).read_bytes()
        assert data == (directory / path).read_bytes()
        assert bytes.fromhex(record["sha256"]) in elf
        split = record["metadata_bytes"]
        assert data[:split] not in elf and data[split:] not in elf
        if name == "libanswer":
            assert ".xaur-plan" in record["members"]

    with serving(dirs) as address:
        for failure, status, check in (("", 0, "append"), ("", 0, "change"),
                                       ("demo", 1, ""), ("libanswer", 2, "")):
            radio = TCP(address, names, {failure: "digest"})
            cases.clear()
            packets.clear()
            expected = ["ELF OK", "No mirror: unlisted"]
            for name in names:
                expected.append("Mirror digest mismatch" if name == failure else f"Cached {name} SHA256 OK")
            transfer(elf, "\r\n".join(expected + [f"Exit {status}"]))
            for name in names:
                if name == failure:
                    cases.append(("ls /ram/aur/" + name, "Not found"))
                else:
                    expected_meta = (work / name / ".SRCINFO").read_text().rstrip().replace("\n", "\r\n")
                    cases.append((f"cat /ram/aur/{name}/.SRCINFO", expected_meta))
            if check:
                transfer(elf, "ELF OK\r\nCache mismatch: demo\r\nCache mismatch: libanswer\r\nExit 0",
                         " " + check)
            boot(IMAGE.read_bytes(), tuple(cases), packets, com2=radio)
            assert radio.requests == names and radio.closes == 2


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(dir=ROOT / "build", prefix="obj_aur_mirrors_") as tmp:
        work = Path(tmp)
        with patch.object(mirror, "BUILD", work):
            exercise(work)
    print("XILIANOS AUR MULTI MIRROR I386 PASS")
