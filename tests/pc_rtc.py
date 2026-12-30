# SPDX-License-Identifier: GPL-3.0-only
"""Exercise the PC RTC reader with scripted CMOS register samples."""
from calendar import timegm
from ctypes import CDLL, POINTER, c_uint32, byref
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
FAKE = r"""
#include <stdint.h>
static unsigned index_port, reads, busy;
static uint8_t regs[16];
void set_rtc(int sec, int min, int hour, int day, int month, int year, int mode, int fault) {
  regs[0] = sec; regs[2] = min; regs[4] = hour;
  regs[7] = day; regs[8] = month; regs[9] = year; regs[11] = mode;
  busy = fault;
  reads = 0;
}
static void tn20_out(unsigned port, unsigned index) {
  if (port != 0x70 || index >= 16) __builtin_trap();
  index_port = index;
}
static uint8_t tn20_in(unsigned port) {
  if (port != 0x71) __builtin_trap();
  if (index_port == 10 && busy == 1) return 128;
  if (index_port == 0 && busy == 2 && !reads++) return 59;
  return regs[index_port];
}
"""


def run(work):
    (work / "tn20.h").write_text(FAKE, encoding="ascii")
    library = work / "rtc.dll"
    subprocess.run(["gcc", "-Wall", "-Wextra", "-Werror", "-fPIC", "-shared",
                    "-I", work, ROOT / "boot/pc/rtc.c", "-o", library], check=True)
    # Load into a child process so Windows can release the DLL before cleanup.
    subprocess.run([sys.executable, "-B", __file__, str(library)], check=True)


def verify(library):
    module = CDLL(str(library))
    module.pc_epoch.argtypes = [POINTER(c_uint32)]
    module.set_rtc.restype = None
    for y, m, d in [(1970, 1, 1), (2000, 2, 29), (2024, 3, 1), (2038, 1, 20), (2069, 12, 31)]:
        for hour in (0, 1, 11, 12, 13, 23):
            for mode in (0, 2, 4, 6):
                h = hour if mode & 2 else (hour % 12 or 12)
                fields = [0, 38, h, d, m, y % 100]
                if not mode & 4:
                    fields = [int(str(x), 16) for x in fields]
                if not mode & 2 and hour >= 12:
                    fields[2] |= 128
                module.set_rtc(*fields, mode, 2)
                stamp = c_uint32()
                if module.pc_epoch(byref(stamp)) or stamp.value != timegm((y, m, d, hour, 38, 0)):
                    raise AssertionError((fields, stamp.value))
    for args in [(0, 0, 0, 29, 2, 23, 6, 0), (0, 0, 0, 1, 1, 25, 6, 1),
                 (0x6a, 0, 0, 1, 1, 25, 2, 0), (0, 0, 13, 1, 1, 25, 4, 0)]:
        module.set_rtc(*args)
        stamp = c_uint32(42)
        if module.pc_epoch(byref(stamp)) != -5 or stamp.value != 42:
            raise AssertionError(args)
    print("PC RTC PASS")


if __name__ == "__main__":
    if len(sys.argv) == 2:
        verify(sys.argv[1])
    else:
        (ROOT / "build").mkdir(exist_ok=True)
        with TemporaryDirectory(dir=ROOT / "build", prefix="obj_rtc_") as name:
            run(Path(name))
