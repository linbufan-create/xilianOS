# SPDX-License-Identifier: GPL-3.0-only
"""Run the Tang kernel against a scripted COM2, without a board or Wi-Fi."""
from collections import deque
from boot_i386 import IMAGE, boot


class Radio:
    def __init__(self, present=True):
        self.present = present
        self.scr = 0x38
        self.lcr = self.mcr = self.ier = self.dll = self.dlm = None
        self.rx = deque(b"stale\r\nOK\r\n")
        self.pending = deque()
        self.sent = bytearray()
        self.bad_loop = False
        self.loop_bytes = bytearray()
        self.wait = self.error = 0
        self.replies = deque()

    def read(self, reg):
        if not self.present:
            assert reg == 7
            return 255
        if reg == 7:
            return self.scr
        if reg == 5:
            if self.wait:
                self.wait -= 1
                if not self.wait:
                    self.rx.extend(self.pending)
                    self.pending.clear()
            flags, self.error = self.error, 0
            return 0x60 | flags | bool(self.rx)
        assert reg == 0 and self.lcr == 3
        return self.rx.popleft()

    def write(self, reg, value):
        if reg == 7:
            if self.present:
                self.scr = value
            return
        assert self.present
        if reg == 3:
            self.lcr = value
        elif reg == 4:
            self.mcr = value
        elif reg == 2:
            assert value == 7
            self.rx.clear()
        elif reg == 1:
            if self.lcr == 0x83:
                self.dlm = value
            else:
                self.ier = value
        elif reg == 0 and self.lcr == 0x83:
            self.dll = value
        else:
            assert reg == 0 and (self.dll, self.dlm, self.lcr, self.ier) == (15, 0, 3, 0)
            assert self.scr == 0x38
            if self.mcr == 16:
                self.loop_bytes.append(value)
                self.rx.append(value ^ self.bad_loop)
                return
            assert self.mcr == 0
            self.sent.append(value)
            if value == 10:
                expected, reply = self.replies.popleft()
                assert self.sent == expected + b"\r\n", self.sent
                self.sent.clear()
                if isinstance(reply, int):
                    self.error = reply
                else:
                    # Let the echo and reply arrive in separate bursts.
                    self.rx.extend(expected + b"\r\r\n")
                    self.pending.extend(reply)
                    self.wait = 150


def main():
    image = IMAGE.read_bytes()
    usage = "wifi loop|probe|status|ip"
    boot(image, (("wifi", usage), ("wifi join", usage), ("wifitest", "Unknown command")))
    absent = "COM2 absent: build FPGA with -Uart2"
    boot(image, (("wifi probe", absent), ("wifi loop", absent)), com2=Radio(False))
    radio = Radio()
    radio.bad_loop = True
    boot(image, (("wifi loop", "COM2 loop mismatch"),), com2=radio)
    assert radio.mcr == 0 and not radio.sent
    radio = Radio()
    cases = [("wifi loop", "COM2 internal loop OK")]

    def query(name, reply, expected):
        cmd = {"probe": b"AT", "status": b"AT+CWSTATE?", "ip": b"AT+CIPSTA?"}[name]
        cases.append(("wifi " + name, expected))
        radio.replies.append((cmd, reply))

    ok = b"\r\nOK\r\n"
    bad = "Invalid AT reply"
    query("probe", ok, "COM2 AT OK")
    for n, state in enumerate(("Station idle", "Associated, waiting for IPv4",
                               "Associated with IPv4", "Station connecting", "Station disconnected")):
        query("status", b'+CWSTATE:%d,"private"\r\n' % n + ok, state)
    query("status", b'+CWSTATE:4,""\r\nOK\r\n', "Station disconnected")
    query("status", b'+CWSTATE:5,"invalid"' + ok, bad)
    query("status", b'+CWSTATE:2,"open' + ok, bad)
    query("status", ok, bad)
    query("ip", b'+CIPSTA:ip:"192.0.2.51"\r\n+CIPSTA:gateway:"192.0.2.1"\r\n'
                b'+CIPSTA:netmask:"255.255.255.0"' + ok, "192.0.2.51")
    for value in (b"300.0.0.1", b"10.0..1", b"1.2.3", b"1.2.3.4.5", b"1.2.3.4\x1b[2J"):
        query("ip", b'+CIPSTA:ip:"' + value + b'"' + ok, bad)
    query("probe", b"ERROR\r\n", "ESP-AT error")
    query("probe", b"NOT OK" + ok, bad)
    query("probe", b"\x00" + ok, bad)
    query("probe", b"x" * 512 + ok, "AT reply too long")
    query("probe", 0x02, "COM2 line error")
    query("probe", 0x08, "COM2 line error")
    query("probe", b"", "COM2 timeout")
    query("probe", ok, "COM2 AT OK")
    cases.append(("pwd", "/sd"))
    boot(image, tuple(cases), com2=radio)
    assert radio.loop_bytes == bytes([85, 170, 0, 255])
    assert not radio.sent and not radio.replies and not radio.rx
    assert radio.scr == 0x38 and radio.mcr == 0
    print("XILIANOS COM2 WIFI PASS")


if __name__ == "__main__":
    main()
