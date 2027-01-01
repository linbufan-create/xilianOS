# SPDX-License-Identifier: GPL-3.0-only
"""Exercise the guest xaur command, including its real compiler and pacman children."""
import argparse
from pathlib import Path
import tempfile

from aur_tinycc import BUILD, replay, qemu_replay


def setup(sdk, courier):
    yield sdk, "TinyCC SDK ready"
    yield BUILD / "pacman_bootstrap.elf", "pacman 3.5.4-1 staged in RAMFS"
    yield courier, "Staged /ram/xaur and /ram/aur"


def success(name, version, *, cached=(), extracted=None, objects=0):
    lines = [f"Cached {base} SHA256 OK" for base in cached]
    lines.extend(f"Extracted /ram/src/{base}" for base in extracted or (name,))
    lines.extend(["Object OK"] * objects)
    lines.extend(["Linked ELF32", f"Built {name} {version} in /ram/local.pkg.tar",
                  f"installed {name} {version}", f"{name}: 1 total file, 0 altered files", "Exit 0"])
    return "xaur -S " + name, "\r\n".join(lines)


def rot13(sdk, courier):
    yield from setup(sdk, courier)
    yield success("rot13", "3-3")
    yield "xaur -S rot13", "Installation target unavailable\r\nExit 1"
    yield "linux /ram/bin/rot13 XilianOS", "KvyvnaBF \r\nExit 0"
    yield "pacman -R --noconfirm rot13", "removed rot13 3-3\r\nExit 0"


def simulate(kernel, sequence, radio=None):
    from boot_i386 import boot
    from uart_elf import cases, packets, transfer
    cases.clear()
    packets.clear()
    for cmd, reply in sequence:
        if isinstance(cmd, tuple):
            program, args = cmd
            transfer(program.read_bytes(), "ELF OK\r\n" + reply, args)
        elif isinstance(cmd, Path):
            transfer(cmd.read_bytes(), "ELF OK\r\n" + reply + "\r\nExit 0")
        else:
            cases.append((cmd, reply))
    boot(kernel.read_bytes(), tuple(cases), packets, gs_tls=True, com2=radio, timeout_us=90_000_000)


def network(work, kernel, sdk):
    from aur_network_i386 import TCP, mirror, serving
    from aur_projects import tree, snapshot
    import build as client

    tree(work)
    snapshot(work / "broken", "broken", {"broken.c": "#error stop\n"})
    names = ["depcheck", "libcalc", "libseed"]
    # left is a sibling of right. Only right's declared dependency may
    # supply its <config.h>, regardless of traversal order.
    scoped = ["scoped", "left", "right", "shared"]
    snapshot(work / "scoped", "scoped", {"scoped.c":
             "int value(void); int main(void){return value();}\n"}, ["left", "right"])
    snapshot(work / "left", "left", {"config.h": "#error unrelated header\n"})
    snapshot(work / "right", "right", {"right.c":
             "#include <config.h>\nint value(void){return RESULT;}\n"}, ["shared"])
    snapshot(work / "shared", "shared", {"config.h": "#define RESULT 42\n"})
    pins = work / "pins"
    pins.mkdir()
    dirs = mirror.prepare_tree(pins, ["depcheck", "broken", "scoped"], "192.168.1.8", 8080, work)
    assert [directory.name for directory in dirs] == names + ["broken"] + scoped
    client.client(work, dirs)
    client.courier(work, [])
    initial = list(setup(sdk, work / "stage.elf"))
    with serving(dirs) as address:
        radio = TCP(address, names)
        steps = initial + [
            ("xaur -S xaur", "Installation target unavailable\r\nExit 1"),
            ("xaur -S pacman", "Installation target unavailable\r\nExit 1"),
            ("xaur -S absent", "No mirror: absent\r\nExit 1"),
            success("depcheck", "2.10-1", cached=names, extracted=reversed(names), objects=3),
            ("linux /ram/bin/depcheck", "resolved 42\r\nExit 0"),
            ("xaur -S depcheck", "Installation target unavailable\r\nExit 1"),
            ("pacman -R --noconfirm depcheck", "removed depcheck 2.10-1\r\nExit 0"),
            success("depcheck", "2.10-1", extracted=reversed(names), objects=3),
            ("linux /ram/bin/depcheck", "resolved 42\r\nExit 0"),
        ]
        simulate(kernel, steps, radio)
        assert radio.requests == names and radio.closes == len(names)
        radio = TCP(address, scoped)
        simulate(kernel, initial + [
            success("scoped", "2.10-1", cached=scoped,
                    extracted=["left", "shared", "right", "scoped"], objects=2),
            ("linux /ram/bin/scoped", "Exit 42"),
        ], radio)
        assert radio.requests == scoped and radio.closes == 4
        radio = TCP(address, names, {"libcalc": "digest"})
        simulate(kernel, initial + [
            ("xaur -S depcheck", "Cached depcheck SHA256 OK\r\nMirror digest mismatch\r\nExit 1"),
            ("ls /ram/aur/libcalc", "Not found"),
            ("ls /ram/bin/depcheck", "Not found"),
        ], radio)
        assert radio.requests == names[:2] and radio.closes == 2
        radio = TCP(address, ["broken"])
        simulate(kernel, initial + [
            ("write /ram/xprogram keep", "OK"),
            ("xaur -S broken", "Cached broken SHA256 OK\r\nBuild workspace occupied\r\nExit 1"),
            ("cat /ram/xprogram", "keep"),
            ("rm /ram/xprogram", "OK"),
            ("xaur -S broken", "Extracted /ram/src/broken\r\n"
             "/ram/src/broken/broken.c:1: error: #error stop\r\nCommand failed: /ram/xtcc\r\n"
             "xaur transaction failed\r\nExit 1"),
            ("ls /ram/bin/broken", "Not found"),
            ("ls /ram/src/broken", "Not found"),
            ("ls /ram/.xaur-build", "Not found"),
            ("write /ram/aur/broken/.SRCINFO changed", "OK"),
            ("xaur -S broken", "Cache mismatch: broken\r\nExit 1"),
            ("cat /ram/aur/broken/.SRCINFO", "changed"),
            ("pacman -Q", "pacman 3.5.4-1\r\nExit 0"),
        ], radio)
        assert radio.requests == ["broken"] and radio.closes == 1


def corpus(work, kernel, sdk, inputs):
    """Fetch source from a real local HTTP server with a simulated serial radio."""
    from aur_network_i386 import TCP, mirror, serving
    from aur_sdk import PROBES, client
    dirs = []
    records = []
    for snapshot in inputs:
        name = snapshot.parent.name
        if name not in PROBES or name == "sdk":
            raise ValueError("unrecognised test snapshot " + name)
        manifest, body = mirror.fetch(name, snapshot / "inputs", library=False)
        dest = work / name
        dest.mkdir()
        mirror.write_snapshot(dest, "192.168.1.8:8080", manifest, body)
        dirs.append(dest)
        records.append((name, manifest["version"]))
    client.client(work, dirs)
    client.courier(work, [])
    with serving(dirs) as address:
        for name, version in records:
            radio = TCP(address, [name])
            steps = list(setup(sdk, work / "stage.elf"))
            _, args, result = PROBES[name]
            if name in ("hexd", "xdump", "minised"):
                steps.append(("write /ram/test XOS!", "OK"))
            if name == "qprint":
                steps.append(("write /ram/qp X=69lian=21", "OK"))
            steps.append(success(name, version, cached=[name],
                                 objects=2 if name in ("minised", "qprint") else 0))
            if name == "urlencode":
                steps.extend([("cd /ram/bin", "OK"),
                              ((BUILD / "PIPELINE.ELF", " pacman -Q urlencode | urlencode"),
                               "urlencode+1.6.0-1%0a\r\nExit 0"),
                              ("cd /ram", "OK")])
            else:
                steps.append((f"linux /ram/bin/{name} {args}", result + "\r\nExit 0"))
            steps.extend([(f"pacman -R --noconfirm {name}", f"removed {name} {version}\r\nExit 0"),
                          ("pacman -Q", "pacman 3.5.4-1\r\nExit 0")])
            simulate(kernel, steps, radio)
            assert radio.requests == [name] and radio.closes == 1
            print("Installed, ran and removed", name, version, flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sdk", type=Path, default=BUILD / "tinycc/stage.elf")
    parser.add_argument("--kernel", type=Path, default=BUILD / "XilianOS.bin")
    parser.add_argument("--client", type=Path, help="courier including rot13 3-3 for local install")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--sources", type=Path, nargs="+", help="reviewed --auto directories")
    mode.add_argument("--rtl", action="store_true")
    mode.add_argument("--iso", type=Path)
    args = parser.parse_args()
    if args.sources:
        if args.client:
            parser.error("--sources builds its own network client")
        with tempfile.TemporaryDirectory(dir=BUILD, prefix="obj_xaur_corpus_") as tmp:
            corpus(Path(tmp), args.kernel, args.sdk, args.sources)
    elif args.client:
        steps = rot13(args.sdk, args.client)
        if args.rtl:
            replay(steps, args.kernel)
        elif args.iso:
            qemu_replay(args.iso, steps)
        else:
            simulate(args.kernel, steps)
    else:
        if args.iso or args.rtl:
            parser.error("--iso and --rtl require --client")
        with tempfile.TemporaryDirectory(dir=BUILD, prefix="obj_xaur_sync_") as tmp:
            network(Path(tmp), args.kernel, args.sdk)
    print("XILIANOS AUR SYNC PASS")


if __name__ == "__main__":
    main()
