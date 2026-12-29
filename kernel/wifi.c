/* SPDX-License-Identifier: GPL-3.0-only */
/* Exclusive, foreground COM2 diagnostics for the optional TN20 UART.
 * No console output while receiving: the hardware FIFO holds only 16 bytes. */
#include "wifi.h"
#include "console.h"
#include "tn20.h"

enum { DATA = 0x2f8, IER, FCR, LCR, MCR, LSR, MSR, SCR };
enum { RX_READY = 1, LINE_ERROR = 0x1e, TX_READY = 0x20, TX_IDLE = 0x40 };
enum { POLLS = 20000, LOOP = 0x10, DIVISOR = 15 };
enum query { PROBE, STATUS, IP };

static const char *after(const char *s, const char *prefix) {
  while (*prefix) {
    if (*s++ != *prefix++) return 0;
  }
  return s;
}

static int same(const char *s, const char *word) {
  const char *end = after(s, word);
  return end && !*end;
}

static int present(void) {
  uint8_t old = tn20_in(SCR);
  tn20_out(SCR, 0x5a);
  int ok = tn20_in(SCR) == 0x5a;
  tn20_out(SCR, 0xa5);
  ok = ok && tn20_in(SCR) == 0xa5;
  tn20_out(SCR, old);
  return ok;
}

static const char *wait_for(unsigned mask) {
  for (unsigned i = 0; i < POLLS; ++i) {
    uint8_t s = tn20_in(LSR);
    if (s & LINE_ERROR) return "COM2 line error";
    if (s & mask) return 0;
  }
  return "COM2 timeout";
}

static const char *loopback(void) {
  static const uint8_t pattern[] = {0x55, 0xaa, 0x00, 0xff};
  for (unsigned i = 0; i < sizeof pattern; ++i) {
    const char *error = wait_for(TX_READY);
    if (error) return error;
    tn20_out(DATA, pattern[i]);
    error = wait_for(RX_READY);
    if (error) return error;
    if (tn20_in(DATA) != pattern[i]) return "COM2 loop mismatch";
  }
  return "COM2 internal loop OK";
}

/* Accept just four decimal octets inside quotes. Never print raw AT text. */
static char *ipv4(char *s) {
  if (*s++ != '"') return 0;
  char *start = s;
  for (int i = 0; i < 4; ++i) {
    unsigned n = 0, value = 0;
    while (*s >= '0' && *s <= '9') {
      if (++n > 3) return 0;
      value = value * 10 + (*s++ - '0');
    }
    if (!n || value > 255 || *s != (i == 3 ? '"' : '.')) return 0;
    ++s;
  }
  if (*s) return 0;
  s[-1] = 0;
  return start;
}

static const char *parse(enum query op, char *buf, const char *command) {
  static const char *const states[] = {
    "Station idle", "Associated, waiting for IPv4", "Associated with IPv4",
    "Station connecting", "Station disconnected"
  };
  const char *result = 0;
  const char *bad = "Invalid AT reply";
  while (*buf) {
    char *line = buf;
    while (*buf && *buf != '\r' && *buf != '\n') ++buf;
    if (*buf != '\r') return bad;
    *buf++ = 0;
    if (*buf == '\r' && same(line, command)) ++buf;  /* Echo may add CR. */
    if (*buf++ != '\n') return bad;
    if (!*line || same(line, command)) continue;
    if (same(line, "ERROR") || same(line, "FAIL")) return "ESP-AT error";
    if (same(line, "OK")) {
      if (*buf) return bad;
      if (op == PROBE) return "COM2 AT OK";
      return result ? result : bad;
    }
    const char *state = after(line, "+CWSTATE:");
    if (op == STATUS && state) {
      if (result || *state < '0' || *state > '4' || state[1] != ',' ||
          state[2] != '"' || state[3] == 0 || buf[-3] != '"') return bad;
      result = states[*state - '0'];
    } else if (op == IP && after(line, "+CIPSTA:ip:")) {
      if (result) return bad;
      result = ipv4(line + sizeof("+CIPSTA:ip:") - 1);
      if (!result) return bad;
    } else if (op != IP || !(after(line, "+CIPSTA:gateway:") ||
               after(line, "+CIPSTA:netmask:") || after(line, "+CIPSTA:ip6ll:") ||
               after(line, "+CIPSTA:ip6gl:"))) {
      return bad;
    }
  }
  return bad;
}

static const char *request(enum query op) {
  static char reply[512];
  const char *cmd = op == PROBE ? "AT" : op == STATUS ? "AT+CWSTATE?" : "AT+CIPSTA?";
  for (const char *p = cmd; ; ++p) {
    const char *error = wait_for(TX_READY);
    if (error) return error;
    if (!*p) {
      tn20_out(DATA, '\r');
      error = wait_for(TX_READY);
      if (error) return error;
      tn20_out(DATA, '\n');
      break;
    }
    tn20_out(DATA, *p);
  }

  /* One transaction budget, including noise. Parse only after the UART
   * goes quiet so a long burst does not overrun the compact processor. */
  unsigned used = 0, quiet = 0;
  for (unsigned i = 0; i < POLLS; ++i) {
    uint8_t s = tn20_in(LSR);
    if (s & LINE_ERROR) return "COM2 line error";
    if (s & RX_READY) {
      if (used == sizeof reply - 1) return "AT reply too long";
      char byte = tn20_in(DATA);
      if (!byte) return "Invalid AT reply";
      reply[used++] = byte;
      quiet = 0;
    } else if (used && ++quiet == 64 && reply[used - 1] == '\n') {
      reply[used] = 0;
      unsigned pos = used - 1;
      while (pos && reply[pos - 1] != '\n') --pos;
      const char *last = reply + pos;
      if (same(last, "OK\r\n") || same(last, "ERROR\r\n") || same(last, "FAIL\r\n"))
        return parse(op, reply, cmd);
    }
  }
  return "COM2 timeout";
}

void wifi_command(const char *arg) {
  int loop = same(arg, "loop");
  enum query op = PROBE;
  if (same(arg, "status")) op = STATUS;
  else if (same(arg, "ip")) op = IP;
  else if (!loop && !same(arg, "probe")) {
    con_puts(WIFI_USAGE);
    return;
  }
  if (!present()) {
    con_puts("COM2 absent: build FPGA with -Uart2\r\n");
    return;
  }
  tn20_out(LCR, 0x83);
  tn20_out(DATA, DIVISOR);
  tn20_out(IER, 0);
  tn20_out(LCR, 3);
  tn20_out(IER, 0);
  tn20_out(MCR, loop ? LOOP : 0);
  tn20_out(FCR, 7);
  const char *result = loop ? loopback() : request(op);
  if (loop) {
    const char *error = wait_for(TX_IDLE);
    if (error) result = error;
    tn20_out(MCR, 0);
  }
  tn20_out(FCR, 7);
  con_puts(result);
  con_puts("\r\n");
}
