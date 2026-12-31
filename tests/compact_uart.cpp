// SPDX-License-Identifier: GPL-3.0-only
// Exercise the unmodified compact RTL with byte RAM and port-level UART.
// No board peripherals or boot-media writes. Fail on the first differing byte.
#include "Vxilian32_compact.h"
#include <algorithm>
#include <fstream>
#include <iterator>
#include <iostream>
#include <stdexcept>
#include <string>

static unsigned char ram[8388608];
static unsigned cycle;
double sc_time_stamp() { return cycle; }

static std::string load(const char *name) {
  std::ifstream input(name, std::ios::binary);
  if (!input) throw std::runtime_error(name);
  return {std::istreambuf_iterator<char>(input), std::istreambuf_iterator<char>()};
}

int main(int argc, char **argv) {
  if (argc < 4 || argc > 7) return 2;
  const auto kernel = load(argv[1]);
  const auto rx = load(argv[2]);
  const auto tx = load(argv[3]);
  // Optional two-byte SDHC or NOR port trace. Match address, direction
  // and outgoing bytes before supplying each recorded response.
  const bool nor = argc == 7 && std::string(argv[5]) == "--nor";
  const unsigned first = nor ? 0x9c : 0x90, last = nor ? 0x9d : 0x97;
  const auto media = argc == 7 ? load(argv[6]) : std::string();
  if (argc == 7 && (media.empty() || media.size() % 2)) return 2;
  size_t offset = 0;
  if (kernel.empty() || kernel.size() > 0x40000 - 0x2000 || rx.empty() || tx.empty()) return 2;
  std::copy(kernel.begin(), kernel.end(), ram + 0x2000);
  Vxilian32_compact cpu;
  cpu.clk_i = 0;
  cpu.rst_ni = 0;
  cpu.err_i = 0;
  cpu.ready_i = 1;
  // One 16-bit reset line: mov esp,0x800000 / jmp 8:0x2000 (XL33 entry).
  cpu.line_i[0] = 0x0000bc66;
  cpu.line_i[1] = 0x00ea0080;
  cpu.line_i[2] = 0xf4000820;
  cpu.line_i[3] = 0xf4f4f4f4;
  cpu.valid_i = cpu.mem_done_i = 0;
  cpu.io_data_i = cpu.mem_rdata_i = 0;
  size_t sent = 0, received = 0;
  auto fail = [&](const char *msg) {
    std::cerr << msg << " IP[15:0]=0x" << std::hex << cpu.ip_o
              << " port=0x" << cpu.io_port_o << std::dec
              << " RX=" << sent << " TX=" << received << "\n";
    return 1;
  };
  // A streaming test first installs packages or the compiler. Count setup as a
  // distinct phase only after verifying its entire UART reply. The CPU,
  // cycle count, injected stalls and guest state continue uninterrupted.
  const size_t setup = argc >= 5 ? std::stoul(argv[4]) : 0;
  if (argc >= 5 && (!setup || setup >= tx.size())) return 2;
  // The optional compiler test transfers a full SDK and then builds programs.
  // Preserve the original 300M per phase for all existing invocations.
  if (argc >= 6 && !nor && std::string(argv[5]) != "--compiler") return 2;
  const unsigned budget = argc >= 6 ? 1800000000u : 300000000u;
  unsigned deadline = budget;
  for (cycle = 0; cycle < deadline; ++cycle) {
    cpu.clk_i = 0;
    cpu.rst_ni = cycle >= 3;
    cpu.eval();
    if (cpu.fault_o) return fail("CPU fault");
    if (cpu.halted_o) {
      if (sent != rx.size() || received != tx.size()) return fail("Premature HLT");
      if (offset != media.size()) return fail("Incomplete media replay");
      cpu.final();
      std::cout << "Compact RTL completed in " << cycle << " clocks\n";
      return 0;
    }
    cpu.valid_i = cpu.fetch_o;
    if (cpu.fetch_o && cpu.addr_o != 0xfffffff0u) return fail("Unexpected ROM address");
    // Inject deterministic stalls on both RAM code and data requests.
    cpu.mem_done_i = cpu.mem_req_o && (cycle % 7 != 2);
    if (cpu.mem_done_i) {
      cpu.mem_rdata_i = ram[cpu.mem_addr_o];
      if (cpu.mem_we_o) ram[cpu.mem_addr_o] = cpu.mem_wdata_o;
    }
    if (cpu.io_cs_o) {
      if (!media.empty() && cpu.io_port_o >= first && cpu.io_port_o <= last) {
        const unsigned op = cpu.io_port_o - first + (cpu.io_we_o ? 8 : 0);
        if (offset == media.size() || (unsigned char)media[offset++] != op) return fail("Media port mismatch");
        unsigned char data = media[offset++];
        if (cpu.io_we_o) {
          if (cpu.io_data_o != data) return fail("Media command mismatch");
        } else cpu.io_data_i = data;
      } else if (cpu.io_we_o) {
        if (cpu.io_port_o != 0x3f8) return fail("Unexpected OUT");
        if (received == tx.size() || cpu.io_data_o != (unsigned char)tx[received])
          return fail("UART mismatch");
        ++received;
        std::cout.put((char)cpu.io_data_o);
        if (cpu.io_data_o == 10) std::cout.flush();
        if (received == setup) {
          std::cerr << "Verified setup in " << cycle << " clocks\n";
          deadline = cycle + budget;
        }
      } else {
        switch (cpu.io_port_o) {
          case 0x3fd:
            // Do not let the boot selector consume the first shell command.
            cpu.io_data_i = 0x20 | (sent != rx.size() && (!nor || received >= setup));
            break;
          case 0x3f8:
            if (sent == rx.size()) return fail("UART underflow");
            cpu.io_data_i = rx[sent++];
            break;
          case 0xb0: cpu.io_data_i = 0xff; break;  // Legacy profile only.
          case 0x99: cpu.io_data_i = 0x80; break;
          case 0x9a: cpu.io_data_i = 1; break;
          case 0x90: case 0x3d0: cpu.io_data_i = 0xff; break;
          default: return fail("Unexpected IN");
        }
      }
    }
    cpu.clk_i = 1;
    cpu.eval();
  }
  return fail("Cycle budget exceeded");
}
