# SPDX-License-Identifier: GPL-3.0-only
"""Run the pacman Linux i386 guest through the real kernel UART receiver."""
from boot_i386 import IMAGE, boot
from uart_elf import cases, packets, transfer

pm = IMAGE.with_name("pacman.elf").read_bytes()
fixture = IMAGE.with_name("pm_fixture.elf").read_bytes()
token = "712fa890"
base = "/ram/p" + token


def send(elf, argv, reply):
    if len("linux :uart " + argv) > 63:
        raise AssertionError("UART command too long")
    transfer(elf, "ELF OK\r\n" + reply.replace("\n", "\r\n"), " " + argv)


def query(operation, target, reply):
    send(pm, f"{operation} --config {base}/c{target}", reply)


if __name__ == "__main__":
    cases.append(("write /ram/keep sentinel", "OK"))
    send(fixture, "init " + token, "Fixture ready\nExit 0")
    send(fixture, "init " + token, "Fixture refused\nExit 1")
    query("-Q", "", "alpha 7-1\nstar-core 1.2-3\nExit 0")
    query("--query --quiet", "", "alpha\nstar-core\nExit 0")
    query("-Q", " star-core", "star-core 1.2-3\nExit 0")
    query("-Ql", " star-core", "star-core /ram/usr/bin/star\nstar-core /ram/etc/star.conf\nExit 0")
    query("-Qql", " alpha", "/ram/usr/bin/alpha\nExit 0")
    send(pm, f"-Qqk -r {base} --config {base}/c",
         f"alpha {base}/usr/bin/alpha\nstar-core {base}/usr/bin/star\n"
         f"star-core {base}/etc/star.conf\nExit 1")
    query("-Q", " ghost", 'error: package "ghost" not found\nExit 1')
    query("-Q", f" -b {base}/b", "star-core 2.0-1\nExit 0")
    query("-Ql", f" -b {base}/b", "star-core /ram/usr/bin/star2\nExit 0")
    send(fixture, "clean " + token, "Fixture removed\nExit 0")
    cases.append(("cat /ram/keep", "sentinel"))
    cases.append(("ls /ram", "8 keep"))
    boot(IMAGE.read_bytes(), tuple(cases), packets)
    print("XILIANOS PACMAN LOCAL QUERY PASS")
