# SPDX-License-Identifier: GPL-3.0-only
"""Install the makepkg-built programs with the UART pacman and run it from RAMFS."""
import argparse
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import tarfile

BUILD = Path(__file__).resolve().parents[1] / "build"
# Independent expectations for makepkg ports and one locally packed size probe.
RECIPES = {
    "xosdyn": ("1.0-1", "i386 dynamic linking demo", ("dyn", "ld-xos", "libsum.so")),
    "bgrep": ("1.0-1", "Binary grep", ("bgrep",)),
    "fex": ("2.0.0-1", "Flexible field/token extraction", ("fex",)),
    "qprint": ("1.1-1", "Quoted-Printable format (RFC1521) encode / decode.", ("qprint",)),
    "csvquote": ("0.r52.baf37fa-1", "smart and simple CSV processing on the command line", ("csvquote",)),
    "hexd": ("1.1.0-1", "colourful, human-friendly hexdump tool", ("hexd",)),
    "minised": ("1.16-2", "Smaller, faster sed implementation", ("minised",)),
    "ddate": ("0.2.2-3", "PERPETUAL DATE CONVERTER FROM GREGORIAN TO POEE CALENDAR", ("ddate",)),
    "grepcidr": ("2.0-1", "Filter IPv4 and IPv6 addresses matching CIDR patterns", ("grepcidr",)),
    "urlencode": ("1.6.0-1", "base64-like encoder/decoder for URL percent-encoding", ("urlencode",)),
    "xdump": ("1.0.0-1", "Display file contents in hexadecimal and ASCII", ("xdump",)),
    "hello": ("2.12.3-1", "Prints Hello World and more", ("hello",)),
    "pmclient": ("3.5.4-1", "Secondary pacman for payload tests", ("pmclient",)),
    "vercmp": ("3.5.4-1", "Compare two package versions with libalpm", ("vercmp",)),
    "xostext": ("1.0-1", "Read regular files with cat and head", ("cat", "head")),
}


DUMP = ("00000000  5b 6f  70 74  |[opt|\r\n00000004  69 6f  6e 73  |ions|\r\n"
        "00000008  5d 0a         |].|\r\n0000000a\r\nExit 0")
HEXD = "    0000  58 4f 53 21  XOS!\r\nExit 0"
CSVQUOTE = "1,Qa\x1fbQ\r\nExit 0"


def artifact(name):
    data = (BUILD / name).read_bytes()
    print(name, "SHA256", sha256(data).hexdigest())
    return data


def filename(program):
    if program in RECIPES["xosdyn"][2]:
        return program
    return "pacman.elf" if program == "pmclient" else f"makepkg_{program}.elf"


def dynamic_cases(base):
    cmd = f"linux {base}/bin/ld-xos {base}/bin/dyn"
    return [(cmd + " 7", "dynamic 42\r\nExit 0"), (cmd + " 4", "dynamic 39\r\nExit 0"),
            (cmd + " x", "Exit 2"),
            (f"linux {base}/bin/ld-xos {base}/bin/libsum.so", "ld-xos: invalid PIE\r\nExit 126")]


def bgrep_cases(base, path):
    return [
        (f"ls {path}", "Not found"),
        (f"write {path} XOS-XOS", "OK"),
        (f"linux {base}/bin/bgrep -c 584f53 {path}", "2\r\nExit 0"),
        (f"linux {base}/bin/bgrep -b 58??53 {path}", "00000000\r\n00000004\r\nExit 0"),
        (f"linux {base}/bin/bgrep -c 00 {path}", "0\r\nExit 1"),
        (f"cat {path}", "XOS-XOS"),
        (f"rm {path}", "OK"),
        (f"ls {path}", "Not found"),
    ]


def fex_cases(base, path):
    return [
        (f"ls {path}", "Not found"),
        (f"write {path} red:green:blue", "OK"),
        (f"linux {base}/bin/fex -f {path} :2", "green\r\nExit 0"),
        (f"linux {base}/bin/fex -f {path} :{{1,-1}}", "red:blue\r\nExit 0"),
        (f"cat {path}", "red:green:blue"),
        (f"rm {path}", "OK"),
        (f"ls {path}", "Not found"),
    ]


def qprint_cases(base, path):
    # No newline in the input. In encode mode qprint emits a final soft break.
    return [
        (f"ls {path}", "Not found"),
        (f"write {path} X=69lian=21", "OK"),
        (f"linux {base}/bin/qprint -d {path}", "Xilian!\r\nExit 0"),
        (f"linux {base}/bin/qprint -e {path}", "X=3D69lian=3D21=\r\nExit 0"),
        (f"cat {path}", "X=69lian=21"),
        (f"rm {path}", "OK"),
        (f"ls {path}", "Not found"),
    ]


def check_package(name):
    version, description, programs = RECIPES[name]
    package = artifact(f"{name}-{version}-i386.pkg.tar")
    carrier = artifact(f"pm_{name}.elf")
    if carrier.count(package) != 1:
        raise AssertionError(f"Expected one byte-identical archive in pm_{name}.elf")
    with tarfile.open(fileobj=BytesIO(package), mode="r:") as tar:
        if tar.getnames() != [".PKGINFO", *("bin/" + p for p in programs)]:
            raise AssertionError("Unexpected board package contents")
        meta = tar.getmember(".PKGINFO")
        size = sum(tar.getmember("bin/" + p).size for p in programs)
        expected = (f"pkgname = {name}\npkgver = {version}\narch = i386\nsize = {size}\n"
                    f"pkgdesc = {description}\nlicense = GPL3\n").encode("ascii")
        if not meta.isfile() or meta.size != len(expected) or tar.extractfile(meta).read() != expected:
            raise AssertionError("Unexpected board package metadata")
        for program in programs:
            payload = artifact(filename(program))
            if program == "pmclient" and not 65536 < len(payload) <= 98304:
                raise AssertionError("Expected an executable in the extended size range")
            member = tar.getmember("bin/" + program)
            if not member.isfile() or member.mode != 0o755 or tar.extractfile(member).read() != payload:
                raise AssertionError(f"Incorrect executable: {program}")
    return carrier


def run(kernel, name, carrier):
    from boot_i386 import boot
    from uart_elf import cases, packets, transfer

    pm = artifact("pacman.elf")
    bootstrap = artifact("pacman_bootstrap.elf")
    if bootstrap.count(pm) != 1:
        raise AssertionError("Rebuild pacman_bootstrap.elf with the current pacman.elf")

    def send(guest, args, reply):
        transfer(guest, "ELF OK\r\n" + reply.replace("\n", "\r\n"), " " + args if args else "")

    token = "38e1b706"
    base = "/ram/t" + token
    version, description, programs = RECIPES[name]
    label = f"{name} {version}"
    count = "1 total file" if len(programs) == 1 else f"{len(programs)} total files"
    integrity = f"{name}: {count}, 0 altered files"
    listing = "".join(f"{name} {base}/bin/{p}\n" for p in programs)
    send(bootstrap, "", "pacman 3.5.4-1 staged in RAMFS\nExit 0")
    send(carrier, "init " + token, "Archive ready\nExit 0")
    send(carrier, "init " + token, "Fixture refused\nExit 1")
    send(pm, f"-U --noconfirm -r {base} {base}/a", f"installed {label}\nExit 0")
    send(pm, f"-Q -r {base}", f"{label}\nExit 0")
    send(pm, f"-Ql -r {base} {name}", listing + "Exit 0")
    send(pm, f"-Qkk -r {base} {name}", integrity + "\nExit 0")
    send(carrier, "check " + token, "Payload verified\nExit 0")
    if name == "vercmp":
        tool = base + "/bin/vercmp"
        cases.extend([
            (f"linux {tool} 1.9-1 1.10-1", "-1\r\nExit 0"),
            (f"linux {tool} 3.5.4 3.5.4-1", "0\r\nExit 0"),
            (f"linux {tool} 1:1.0-1 9.9-9", "1\r\nExit 0"),
        ])
    elif name == "qprint":
        cases.extend(qprint_cases(base, base + "/i"))
    elif name == "bgrep":
        cases.extend(bgrep_cases(base, base + "/i"))
    elif name == "xosdyn":
        cases.extend(dynamic_cases(base))
    elif name == "fex":
        cases.extend(fex_cases(base, base + "/i"))
    elif name == "csvquote":
        cases.extend([
            (f"write {base}/i 1,Qa,bQ", "OK"),
            (f"linux {base}/bin/csvquote -q Q {base}/i", CSVQUOTE),
            (f"cat {base}/i", "1,Qa,bQ"),
            (f"rm {base}/i", "OK"),
        ])
    elif name == "hexd":
        cases.extend([
            (f"write {base}/i XOS!", "OK"),
            (f"linux {base}/bin/hexd -p -w4 {base}/i", HEXD),
            (f"cat {base}/i", "XOS!"),
            (f"rm {base}/i", "OK"),
        ])
    elif name == "minised":
        cases.extend([
            (f"write {base}/i red-red", "OK"),
            (f"linux {base}/bin/minised s/red/blue/g {base}/i", "blue-blue\r\nExit 0"),
            (f"linux {base}/bin/minised s/red/blue/ {base}/i", "blue-red\r\nExit 0"),
            (f"cat {base}/i", "red-red"),
            (f"rm {base}/i", "OK"),
        ])
    elif name == "ddate":
        cases.extend([
            (f"linux {base}/bin/ddate 29 2 2024", "St. Tib's Day, 3190 YOLD\r\nExit 0"),
            (f"linux {base}/bin/ddate 29 2 2023", "Invalid date -- out of range\r\nExit 255"),
        ])
    elif name == "grepcidr":
        cases.extend([
            (f"write {base}/i 192.0.2.7", "OK"),
            (f"linux {base}/bin/grepcidr -c 192.0.2.7 {base}/i", "1\r\nExit 0"),
            (f"linux {base}/bin/grepcidr -c 192.0.2.8 {base}/i", "0\r\nExit 1"),
            (f"cat {base}/i", "192.0.2.7"),
            (f"rm {base}/i", "OK"),
        ])
    elif name == "urlencode":
        cases.append((f"linux {base}/bin/urlencode -f /ram/pm.conf", "%5boptions%5d%0a\r\nExit 0"))
        cases.append((f"linux {base}/bin/urlencode -f /ram/pm.conf -u", "%5Boptions%5D%0A\r\nExit 0"))
    elif name == "xdump":
        cases.append((f"linux {base}/bin/xdump -w 4 /ram/pm.conf", DUMP))
    elif name == "hello":
        tool = base + "/bin/hello"
        cases.extend([
            (f"linux {tool}", "Hello, world!\r\nExit 0"),
            (f"linux {tool} -t", "hello, world\r\nExit 0"),
            (f"linux {tool} -g XilianOS", "XilianOS\r\nExit 0"),
            (f"linux {tool} --greeting=Tang", "Tang\r\nExit 0"),
        ])
    elif name == "pmclient":
        cases.append((f"linux {base}/bin/pmclient -Q pacman", "pacman 3.5.4-1\r\nExit 0"))
    else:
        send(pm, f"-Qo -r {base} {base}/bin/head", f"{base}/bin/head is owned by {label}\nExit 0")
        cases.extend([
            (f"linux {base}/bin/cat /ram/pm.conf /ram/pm.conf", "[options]\r\n[options]\r\nExit 0"),
            (f"linux {base}/bin/cat {base}/z /ram/pm.conf",
             f"cat: {base}/z: cannot stat file\r\n[options]\r\nExit 1"),
            (f"linux {base}/bin/head -n 1 /ram/pm.conf", "[options]\r\nExit 0"),
            (f"linux {base}/bin/head -n 0 /ram/pm.conf", "Exit 0"),
            (f"linux {base}/bin/head -n 1 {base}/bin", "head: regular file required\r\nExit 1"),
        ])
    send(carrier, "check " + token, "Payload verified\nExit 0")
    send(pm, f"-R --noconfirm -r {base} {name}", f"removed {label}\nExit 0")
    send(pm, f"-Q -r {base} {name}", f'error: package "{name}" not found\nExit 1')
    cases.extend([(f"ls {base}/bin", "(empty)"), (f"ls {base}/db/local", "(empty)"),
                  (f"ls {base}/db/db.lck", "Not found")])
    send(carrier, "clean " + token, "Fixture removed\nExit 0")
    cases.extend([(f"ls {base}", "Not found"), ("pacman -Q", "pacman 3.5.4-1\r\nExit 0")])
    # Exercise the documented workflow with the shell's own installed client.
    send(carrier, "put", "Saved /ram/local.pkg.tar\nExit 0")
    send(carrier, "put", "Package transfer refused\nExit 1")
    size = sum((BUILD / filename(p)).stat().st_size for p in programs)
    files = "".join(f"{name} /ram/bin/{p}\r\n" for p in programs)
    cases.extend([
        ("pacman -Qpil /ram/local.pkg.tar",
         f"Name           : {name}\r\nVersion        : {version}\r\n"
         f"Depends On     : None\r\nInstalled Size : {size} bytes\r\n"
         f"Architecture   : i386\r\nDescription    : {description}\r\n\r\n"
         f"{files}Exit 0"),
        ("pacman -U --noconfirm /ram/local.pkg.tar", f"installed {label}\r\nExit 0"),
        (f"pacman -Qkk {name}", integrity + "\r\nExit 0"),
    ])
    if name == "vercmp":
        cases.append(("linux /ram/bin/vercmp 1.9-1 1.10-1", "-1\r\nExit 0"))
    elif name == "qprint":
        cases.extend(qprint_cases("/ram", "/ram/qp"))
    elif name == "bgrep":
        cases.extend(bgrep_cases("/ram", "/ram/bytes"))
    elif name == "xosdyn":
        cases.extend(dynamic_cases("/ram"))
    elif name == "fex":
        cases.extend(fex_cases("/ram", "/ram/fields"))
    elif name == "csvquote":
        cases.extend([
            ("write /ram/csv 1,Qa,bQ", "OK"),
            ("linux /ram/bin/csvquote -q Q /ram/csv", CSVQUOTE),
            ("linux /ram/bin/csvquote -u /ram/csv", "1,Qa,bQ\r\nExit 0"),
            ("cat /ram/csv", "1,Qa,bQ"),
            ("rm /ram/csv", "OK"),
        ])
    elif name == "hexd":
        cases.extend([
            ("write /ram/msg XOS!", "OK"),
            ("linux /ram/bin/hexd -p -w4 /ram/msg", HEXD),
            ("cat /ram/msg", "XOS!"),
            ("rm /ram/msg", "OK"),
        ])
    elif name == "minised":
        cases.append(("linux /ram/bin/minised s/options/XOS/ /ram/pm.conf", "[XOS]\r\nExit 0"))
    elif name == "ddate":
        cases.append(("linux /ram/bin/ddate 1 1 2026", "Sweetmorn, Chaos 1, 3192 YOLD\r\nExit 0"))
    elif name == "grepcidr":
        cases.extend([
            ("write /ram/example 2001:db8::12", "OK"),
            ("linux /ram/bin/grepcidr -c 2001:db8::/32 /ram/example", "1\r\nExit 0"),
            ("linux /ram/bin/grepcidr -c 192.0.2.0/24 /ram/example", "0\r\nExit 1"),
            ("rm /ram/example", "OK"),
        ])
    elif name == "urlencode":
        cases.extend([
            ("write /ram/encoded Tang+Nano%2B20K%21%0a", "OK"),
            ("linux /ram/bin/urlencode -f /ram/encoded -d", "Tang Nano+20K!\r\nExit 0"),
            ("rm /ram/encoded", "OK"),
        ])
    elif name == "xdump":
        cases.append(("linux /ram/bin/xdump -w 4 /ram/pm.conf", DUMP))
    elif name == "hello":
        cases.append(("linux /ram/bin/hello -g XilianOS", "XilianOS\r\nExit 0"))
    elif name == "pmclient":
        cases.append(("linux /ram/bin/pmclient -Q pacman", "pacman 3.5.4-1\r\nExit 0"))
    else:
        cases.extend([
            ("linux /ram/bin/cat /ram/pm.conf", "[options]\r\nExit 0"),
            ("linux /ram/bin/head -n 1 /ram/pm.conf", "[options]\r\nExit 0"),
        ])
    cases.append((f"pacman -R --noconfirm {name}", f"removed {label}\r\nExit 0"))
    cases.extend((f"ls /ram/bin/{p}", "Not found") for p in programs)
    cases.extend([("rm /ram/local.pkg.tar", "OK"), ("pacman -Q", "pacman 3.5.4-1\r\nExit 0")])
    for command, _ in cases:
        if len(command) > 63:
            raise AssertionError(f"Shell command too long: {command}")
    image = kernel.read_bytes()
    print(kernel.name, "SHA256", sha256(image).hexdigest())
    boot(image, tuple(cases), packets)
    print("XILIANOS MAKEPKG I386 PASS")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("kernel", nargs="?", type=Path, default=BUILD / "XilianOS.bin")
    parser.add_argument("--package", choices=RECIPES, default="vercmp")
    parser.add_argument("--check-only", action="store_true", help="verify inputs without Unicorn")
    options = parser.parse_args()
    fixture = check_package(options.package)
    if not options.check_only:
        run(options.kernel, options.package, fixture)
