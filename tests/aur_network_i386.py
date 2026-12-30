# SPDX-License-Identifier: GPL-3.0-only
"""Loopback TCP/HTTP mirror with a COM2 ESP-AT model and the real i386 guest."""
import argparse
from base64 import b64encode
from contextlib import contextmanager
from functools import partial
from hashlib import sha256
from http.server import HTTPServer, SimpleHTTPRequestHandler
import json
from pathlib import Path
from random import Random
import socket
import sys
import tempfile
from threading import Thread
from unittest.mock import patch

import boot_i386
from boot_i386 import IMAGE, x86
from uart_elf import cases, packets, transfer
from wifi_i386 import Radio

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "ports/aur/network"))
import mirror


class Quiet(SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


@contextmanager
def serving(directories):
    """Expose only the selected test inputs to the simulated radio on loopback."""
    with tempfile.TemporaryDirectory(dir=ROOT / "build", prefix="obj_aur_http_") as tmp:
        for directory in directories:
            base = mirror.checked_pin(directory)["base"]
            name = base + ".bin"
            with (Path(tmp) / name).open("xb") as dest:
                dest.write((Path(directory) / "public" / name).read_bytes())
        with HTTPServer(("127.0.0.1", 0), partial(Quiet, directory=tmp)) as server:
            thread = Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                yield server.server_address
            finally:
                server.shutdown()
                thread.join()


class TCP(Radio):
    def __init__(self, address, base, fault=""):
        super().__init__(fault != "absent")
        self.address = address
        self.per_package = fault if isinstance(fault, dict) else {}
        self.fault = fault if isinstance(fault, str) else ""
        self.requests = []
        self.allowed = {
            (f"GET /{name}.bin HTTP/1.0\r\nHost: 192.168.1.8:8080\r\n"
             "Connection: close\r\n\r\n").encode(): name
            for name in ([base] if isinstance(base, str) else base)
        }
        self.sending = self.downloads = self.closes = 0
        self.stream = b""

    def write(self, reg, value):
        if reg != 0 or self.lcr == 0x83:
            return super().write(reg, value)
        assert (self.dll, self.dlm, self.lcr, self.ier, self.mcr) == (15, 0, 3, 0, 0)
        self.sent.append(value)
        if self.sending:
            if len(self.sent) == self.sending:
                request = bytes(self.sent)
                assert request in self.allowed, request
                name = self.allowed[request]
                self.requests.append(name)
                if self.per_package:
                    self.fault = self.per_package.get(name, "")
                with socket.create_connection(self.address, timeout=3) as client:
                    client.sendall(request)
                    with client.makefile("rb") as data:
                        self.stream = data.read()
                assert self.stream.startswith(b"HTTP/1.0 200 ")
                if self.fault == "digest":
                    self.stream = self.stream[:-1] + bytes([self.stream[-1] ^ 1])
                if self.fault == "redirect":
                    self.stream = self.stream.replace(b" 200 ", b" 302 ", 1)
                if self.fault == "truncated":
                    self.stream = self.stream[:-1]
                self.sent.clear()
                self.sending = 0
                self.downloads += 1
                self.delay = True
                self.rx.extend(b"\r\nSEND OK\r\n+IPD,%d\r\n" % len(self.stream))
            return
        # Echo while the command is still going out. The chip only has
        # 16 RX slots, fewer than the longest command.
        if self.sent.startswith(b"AT+CIPSTART"):
            assert len(self.rx) < 16
        self.rx.append(value)
        if not self.sent.endswith(b"\r\n"):
            return
        line = bytes(self.sent[:-2])
        self.sent.clear()
        if line == b"AT":
            result = b"OK"
        elif line == b'AT+CIPSTART="TCP","192.168.1.8",8080':
            result = b"CONNECT\r\nERROR" if self.fault == "start" else b"CONNECT\r\nOK"
        elif line == b"AT+CIPRECVTYPE=1":
            result = b"OK"
        elif line.startswith(b"AT+CIPSEND="):
            self.sending = int(line.split(b"=")[1])
            assert self.sending in {len(request) for request in self.allowed}
            self.rx.extend(b"OK\r\n>")
            return
        elif line == b"AT+CIPRECVLEN?":
            # The ESP32-C3 can leave unused link columns empty. Exercise
            # plain, empty and zero-filled responses on normal transfers.
            suffix = b"" if self.delay else b",,,,," if self.downloads == 1 else b",0,0,0,0"
            value = str(0 if self.delay else len(self.stream)).encode() + suffix
            if self.fault == "multi":
                value = b"1,,3"
            if self.fault == "overflow":
                value = b"4294967297"
            if self.fault == "missing":
                value = b",,,"
            result = b"+CIPRECVLEN:" + value + b"\r\nOK"
            self.delay = False
            if not self.stream:
                result = b"CLOSED"
        elif line.startswith(b"AT+CIPRECVDATA="):
            wanted = int(line.split(b"=")[1])
            assert 1 <= wanted <= min(128, len(self.stream))
            count = min(wanted, 57)
            result = b"+CIPRECVDATA:%d," % count + self.stream[:count] + b"\r\nOK"
            if self.fault == "oversize":
                result = b"+CIPRECVDATA:129,"
            self.stream = self.stream[count:]
        elif line == b"AT+CIPCLOSE":
            self.closes += 1
            result = b"ERROR"
        else:
            raise AssertionError(line)
        self.rx.extend(result + b"\r\n")


def exercise(directory, courier, tinycc=False):
    manifest = json.loads((directory / "manifest.json").read_text())
    base, size = manifest["base"], manifest["metadata_bytes"]
    if tinycc and (not courier or base != "rot13" or manifest["version"] != "3-3"):
        raise ValueError("--tinycc requires a trusted rot13 3-3 mirror and empty client")
    elf = (directory / "download.elf").read_bytes()
    public = directory / "public"
    body = (public / (base + ".bin")).read_bytes()
    assert body[:size] not in elf and body[size:] not in elf
    assert sha256(body).hexdigest() == manifest["sha256"]
    with serving([directory]) as address:
        for fault, text in [
            ("absent", "COM2 absent"),
            ("start", "Mirror connection failed"),
            ("multi", "Mirror transfer failed"),
            ("missing", "Mirror transfer failed"),
            ("overflow", "Mirror transfer failed"),
            ("redirect", "Mirror transfer failed"),
            ("oversize", "Mirror transfer failed"),
            ("truncated", "Mirror transfer failed"),
            ("digest", "Mirror digest mismatch"),
            ("", f"Cached {base} SHA256 OK"),
        ]:
            cases.clear()
            packets.clear()
            radio = TCP(address, base, fault)
            transfer(elf, f"ELF OK\r\n{text}\r\nExit {int(bool(fault))}")
            if fault:
                cases.append(("ls /ram/aur/" + base, "Not found"))
            else:
                transfer(elf, "ELF OK\r\nSource cache refused\r\nExit 1")
                if courier:
                    transfer(courier.read_bytes(), "ELF OK\r\nStaged /ram/xaur and /ram/aur\r\nExit 0")
                    cases.append(("linux /ram/xaur extract " + base,
                                  "Extracted /ram/src/" + base + "\r\nExit 0"))
                if tinycc:
                    from aur_tinycc import package_rot13
                    sdk = ROOT / "build/tinycc/stage.elf"
                    transfer(sdk.read_bytes(), "ELF OK\r\nTinyCC SDK ready\r\nExit 0")
                    for cmd, reply in package_rot13():
                        if isinstance(cmd, Path):
                            transfer(cmd.read_bytes(), "ELF OK\r\n" + reply + "\r\nExit 0")
                        else:
                            cases.append((cmd, reply))
            writes = []
            original = boot_i386.enter_gate

            def observe(cpu, vector, vectors):
                if len(vectors) == 1 and vector == 0x80 and cpu.reg_read(x86.UC_X86_REG_EAX) == 4:
                    if cpu.reg_read(x86.UC_X86_REG_EBX) >= 3:
                        data = cpu.reg_read(x86.UC_X86_REG_ECX)
                        writes.append(bytes(cpu.mem_read(data, cpu.reg_read(x86.UC_X86_REG_EDX))))
                original(cpu, vector, vectors)

            with patch.object(boot_i386, "enter_gate", observe):
                boot_i386.boot(IMAGE.read_bytes(), tuple(cases), packets, com2=radio,
                               gs_tls=tinycc, timeout_us=60_000_000 if tinycc else 10_000_000)
            assert writes == ([] if fault else [body[size:], body[:size]])
            assert radio.downloads == (0 if fault in ("absent", "start") else 1 if fault else 2)
            assert radio.closes == (0 if fault == "absent" else 1 if fault else 2)
            print("AUR MIRROR", base, fault or "verified", flush=True)


def fixture(work, large=False):
    source = b"int main(void) {return 0;}\n"
    if large:
        # Exercise a valid first pending count above 65535, while staying
        # below the compressed archive limit. Source data is never compiled.
        source += b"/*" + b64encode(Random(123).randbytes(68 * 1024)) + b"*/\n"
    info = ("pkgbase = sample\npkgver = 1\npkgrel = 2\npkgdesc = Test sample\n"
            "arch = any\nlicense = MIT\nsource = sample.c\nsha256sums = " +
            sha256(source).hexdigest() + "\npkgname = sample\n")
    # Exercise the case where SHA-256 padding needs a second final block.
    size = len(info) + len(mirror.project_archive("sample", {"sample.c": source}))
    if large:
        assert size > 65535
    (work / ".SRCINFO").write_bytes(info.encode() + b"\n" * ((56 - size) % 64))
    (work / "sample.c").write_bytes(source + b" ")
    try:
        mirror.fetch("sample", work)
        raise AssertionError("accepted corrupt upstream file")
    except ValueError as exc:
        assert "mismatch" in str(exc), exc
    (work / "sample.c").write_bytes(source)
    return mirror.prepare("sample", "192.168.1.8", 8080, work)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--mirror", type=Path, help="existing mirror prepared for 192.168.1.8:8080")
    source.add_argument("--large", action="store_true", help="exercise a pending count above 65535")
    parser.add_argument("--client", type=Path, help="optional empty xaur stage.elf")
    parser.add_argument("--tinycc", action="store_true", help="compile and install the downloaded rot13 3-3")
    args = parser.parse_args()
    for host in ("localhost", "127.0.0.1", "1.1.1.1", "10.0.0.1\r\nAT"):
        try:
            mirror.endpoint(host, 80)
            raise AssertionError("accepted a non-LAN address")
        except ValueError:
            pass
    with tempfile.TemporaryDirectory(dir=ROOT / "build", prefix="obj_network_") as tmp:
        with patch.object(mirror, "BUILD", Path(tmp)):
            exercise(args.mirror or fixture(Path(tmp), args.large), args.client, args.tinycc)
    print("XILIANOS AUR MIRROR I386 PASS")
