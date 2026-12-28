// SPDX-License-Identifier: GPL-3.0-only
// Include after the installer payload. The FPGA selects all page addresses.
static int wait_port(unsigned expected) {
  for (unsigned i = 0; i < 1024; ++i)
    if (tn20_in(NOR_CMD) == expected) return 1;
  return 0;
}

static int status(void) {
  tn20_out(NOR_CMD, 0x11);
  if (!wait_port(0xa3)) return -1;
  return tn20_in(NOR_DATA);
}

static int program_page(unsigned pos) {
  tn20_out(NOR_CMD, 0x10);
  if (!wait_port(0xa0) || (status() & 3) != 2) return 0;
  tn20_out(NOR_CMD, 0x12);
  for (unsigned i = pos; i < pos + 256; ++i) {
    if (!wait_port(0xb3)) return 0;
    tn20_out(NOR_DATA, i < sizeof image ? image[i] : 255);
  }
  if (!wait_port(0xa0)) return 0;
  for (unsigned i = 0; i < 4096; ++i) {
    int s = status();
    if (s < 0) return 0;
    if (!(s & 1)) return !(s & 2);
  }
  return 0;
}
