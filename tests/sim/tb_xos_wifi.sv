// SPDX-License-Identifier: GPL-3.0-only
// tests/wifi_rtl.ps1: real compact core, byte RAM, abstract COM1, pin-level
// COM2 and deterministic replies from an ideal 115200 baud ESP-AT peer.
module tb_xos_wifi;
  logic clk, rst_n, fetch, cs, we, req, wr, halted, fault, rx, tx, irq;
  logic [31:0] addr, eax;
  logic [15:0] port, ip;
  logic [22:0] mem;
  logic [7:0] out_data, in_data, write_data, uart_data;
  logic [7:0] ram [0:8388607];
  string commands, expected;
  int sent, seen;
  bit peer_done;
  wire aux = port[15:3] == 13'h05f;

  xilian32_compact #(.EXTERNAL_RAM(1'b1), .UNIFIED(1'b1)) cpu (
    .clk_i(clk), .rst_ni(rst_n), .fetch_o(fetch), .addr_o(addr),
    .ready_i(1'b1), .valid_i(fetch), .err_i(1'b0),
    .line_i(128'hf4f4f4f4_f4000820_00ea0080_0000bc66),
    .io_cs_o(cs), .io_we_o(we), .io_port_o(port),
    .io_data_o(out_data), .io_data_i(in_data),
    .mem_req_o(req), .mem_we_o(wr), .mem_addr_o(mem), .mem_wdata_o(write_data),
    .mem_done_i(req), .mem_rdata_i(ram[mem]), .halted_o(halted),
    .fault_o(fault), .ip_o(ip), .eax_o(eax)
  );
  xilian32_uart16550 #(.DEFAULT_DIVISOR(15)) uart (
    .clk_i(clk), .rst_ni(rst_n), .cs_i(cs && aux), .we_i(we),
    .addr_i(port[2:0]), .wdata_i(out_data), .rdata_o(uart_data),
    .txd_o(tx), .rxd_i(rx), .irq_o(irq)
  );

  always_comb begin
    case (port)
      16'h03fd: in_data = {7'b0010000, sent < commands.len()};
      16'h03f8: in_data = commands.getc(sent);
      16'h0099: in_data = 8'h80;
      16'h009a: in_data = 8'h01;
      default: in_data = aux ? uart_data : 8'hff;
    endcase
  end

  always @(posedge clk) begin
    if (req && wr) ram[mem] <= write_data;
  end

  always @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      sent <= 0;
      seen <= 0;
    end else begin
      if ((fault || irq || (fetch && addr != 32'hfffffff0)))
        $fatal(1, "CPU or IRQ fault ip=%h eax=%h", ip, eax);
      if (cs && port == 16'h03f8) begin
        if (we) begin
          if (seen >= expected.len() || out_data !== expected.getc(seen))
            $fatal(1, "COM1 byte %0d got %h expected %h ip=%h", seen, out_data, expected.getc(seen), ip);
          seen <= seen + 1;
        end else begin
          if (sent >= commands.len()) $fatal(1, "COM1 underflow");
          sent <= sent + 1;
        end
      end
      if (halted) begin
        if (!peer_done || sent != commands.len() || seen != expected.len())
          $fatal(1, "Premature HLT");
        $display("XILIANOS COM2 RTL PASS");
        $finish;
      end
    end
  end

  task automatic exchange(input string request, input string response);
    logic [9:0] frame;
    for (int n = 0; n < request.len(); n++) begin
      @(negedge tx);
      repeat (117) @(negedge clk);
      for (int j = 0; j < 10; j++) begin
        if (j != 0) repeat (234) @(negedge clk);
        frame[j] = tx;
      end
      if (frame !== {1'b1, request.getc(n), 1'b0}) $fatal(1, "Bad COM2 frame %h", frame);
    end
    repeat (500) @(negedge clk);
    for (int n = 0; n < response.len(); n++) begin
      frame = {1'b1, response.getc(n), 1'b0};
      for (int j = 0; j < 10; j++) begin
        rx = frame[j];
        repeat (((j+1)*1875)/8 - (j*1875)/8) @(negedge clk);
      end
    end
  endtask

  initial begin
    clk = 0;
    forever #5 clk = !clk;
  end
  initial begin
    repeat (30000000) @(negedge clk);
    $fatal(1, "Timeout ip=%h sent=%0d seen=%0d", ip, sent, seen);
  end
  initial begin
    $readmemh("image.hex", ram);
    commands = "wifi loop\rwifi probe\rwifi status\rwifi ip\rhalt\r";
    expected = {"XilianOS 0.3-dev\r\nType help for commands.\r\n",
                "\036xos> \r\nCOM2 internal loop OK\r\n",
                "\036xos> \r\nCOM2 AT OK\r\n",
                "\036xos> \r\nAssociated with IPv4\r\n",
                "\036xos> \r\n192.0.2.51\r\n",
                "\036xos> \r\nReturning to ROM\r\n"};
    rst_n = 0;
    rx = 1;
    repeat (5) @(negedge clk);
    rst_n = 1;
    exchange("AT\r\n", "AT\r\r\n\r\nOK\r\n");
    exchange("AT+CWSTATE?\r\n", "+CWSTATE:2,\"test\"\r\n\r\nOK\r\n");
    exchange("AT+CIPSTA?\r\n", {"+CIPSTA:ip:\"192.0.2.51\"\r\n",
             "+CIPSTA:gateway:\"192.0.2.1\"\r\n+CIPSTA:netmask:\"255.255.255.0\"\r\n\r\nOK\r\n"});
    peer_done = 1;
  end
endmodule : tb_xos_wifi
