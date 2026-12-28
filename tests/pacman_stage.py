# SPDX-License-Identifier: GPL-3.0-only
"""Boot the full XilianOS kernel and verify staging, rollback and direct exec."""
from boot_i386 import IMAGE, boot
from uart_elf import cases, packets, transfer


def stage(reply):
    transfer(bootstrap, "ELF OK\r\n" + reply)


if __name__ == "__main__":
    bootstrap = IMAGE.with_name("pacman_bootstrap.elf").read_bytes()
    pm = IMAGE.with_name("pacman.elf").read_bytes()
    if not pm or bootstrap.count(pm) != 1:
        raise AssertionError("Rebuild the bootstrap with this pacman.elf")
    hint = "Stage the pacman ELF with scripts/stage_pacman.ps1"
    cases.extend([("pacman -Q", hint), ("write /ram/pm.conf user", "OK")])
    stage("pacman stage refused: /ram/pm.conf\r\nExit 1")
    cases.extend([("cat /ram/pm.conf", "user"), ("rm /ram/pm.conf", "OK"),
                  ("mkdir /ram/bin", "OK"), ("write /ram/bin/pacman local", "OK")])
    stage("pacman stage refused: /ram/bin/pacman\r\nExit 1")
    cases.extend([("cat /ram/bin/pacman", "local"), ("pacman -Q", hint),
                  ("rm /ram/bin/pacman", "OK"), ("rmdir /ram/bin", "OK")])
    # Leave seven free nodes. Fail after all metadata writes, just before
    # opening the executable, then verify that all seven nodes were released.
    for i in range(56):
        cases.append((f"mkdir /ram/d{i}", "OK"))
    stage("pacman stage failed: /ram/bin/pacman (errno 28)\r\nExit 1")
    cases.extend([("ls /ram/db", "Not found"), ("cat /ram/pm.conf", "Not found"),
                  ("ls /ram/bin", "Not found")])
    for i in range(56):
        cases.append((f"rmdir /ram/d{i}", "OK"))
    cases.extend([("ls /ram", "(empty)"), ("xpm -S uname", "Installed /ram/bin/uname")])
    stage("pacman 3.5.4-1 staged in RAMFS\r\nExit 0")
    stage("pacman stage refused: /ram/db\r\nExit 1")
    # Read the existing database with a transient client from UART, then
    # run the resident client again and verify the original fingerprints.
    transfer(pm, "ELF OK\r\npacman 3.5.4-1\r\nExit 0", " -Q pacman")
    transfer(pm, "ELF OK\r\n/ram/bin/pacman\r\n/ram/pm.conf\r\nExit 0", " -Qql pacman")
    transfer(pm, "ELF OK\r\n/ram/bin/pacman is owned by pacman 3.5.4-1\r\nExit 0",
             " -Qo /ram/bin/pacman")
    cases.extend([
        ("pacman -Q", "pacman 3.5.4-1\r\nExit 0"),
        ("pacman -Qq", "pacman\r\nExit 0"),
        ("pacman -Ql pacman", "pacman /ram/bin/pacman\r\npacman /ram/pm.conf\r\nExit 0"),
        ("pacman -Qkk", "pacman: 2 total files, 0 altered files\r\nExit 0"),
        ("pacman -Qqkk pacman", "Exit 0"),
        ("cd /dev", "OK"),
        ("pacman -Qql pacman", "/ram/bin/pacman\r\n/ram/pm.conf\r\nExit 0"),
        ("pacman -Q ghost", 'error: package "ghost" not found\r\nExit 1'),
        ("xpm -Q", "uname 1-1"),
        ("uname -m", "i386\r\nExit 0"),
        ("linux /ram/bin/pacman -Q", "pacman 3.5.4-1\r\nExit 0"),
        ("append /ram/pm.conf #", "OK"),
        ("pacman -Qqkk", "pacman /ram/pm.conf\r\nExit 1"),
        ("pacman -Qk", "pacman: 2 total files, 0 missing files\r\nExit 0"),
    ])
    boot(IMAGE.read_bytes(), tuple(cases), packets)
    print("XILIANOS PACMAN RAMFS STAGE PASS")
