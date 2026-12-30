// SPDX-License-Identifier: GPL-3.0-only
// Foreground ESP32-C3 AT client on Tang COM2. No credentials, URL input,
// persistent module settings, DNS, redirects or writes outside the cache.
#include "../guest/files.h"
#include "pin.h"
#include <errno.h>
#include <sys/stat.h>

#define CACHE "/ram/aur"
#define DEST CACHE "/" BASE
#define META DEST "/.SRCINFO"
#define ARCHIVE DEST "/src.tar.gz"
enum { DATA = 0x2f8, IER, FCR, LCR, MCR, LSR, MSR, SCR, POLLS = 100000, HEAD = 1024 };
static unsigned char wire[BODY_SIZE + HEAD];
// An AT echo can exceed the 16-byte hardware RX FIFO while transmitting.
static unsigned char pending_rx[128];
static unsigned head, tail;
int matches_sha256(const unsigned char *, unsigned, const unsigned char *);

static inline unsigned char in(unsigned short port) {
  unsigned char value;
  __asm__ volatile("inb %w1,%0" : "=a"(value) : "d"(port));
  return value;
}

static inline void out(unsigned short port, unsigned char byte) {
  __asm__ volatile("outb %0,%w1" : : "a"(byte), "d"(port));
}

static int ready(unsigned bit) {
  for (unsigned i = 0; i < POLLS; ++i) {
    unsigned status = in(LSR);
    if (status & 0x1e) break;
    if (bit == 0x20 && (status & 1)) {
      if (tail >= sizeof pending_rx) break;
      pending_rx[tail++] = in(DATA);
    }
    if (status & bit) return 1;
  }
  return 0;
}

static int send(const char *s) {
  if (head == tail) head = tail = 0;
  while (*s) {
    if (!ready(0x20)) return 0;
    out(DATA, *s++);
  }
  return 1;
}

static int receive(void) {
  if (head != tail) return pending_rx[head++];
  return ready(1) ? in(DATA) : -1;
}

static int line(char *s, int cap) {
  for (int i = 0; i < cap - 1;) {
    int c = receive();
    if (c <= 0) return 0;
    if (c == '\n') {
      s[i] = 0;
      return 1;
    }
    if (c != '\r') s[i++] = c;
  }
  return 0;
}

static int expect(const char *text) {
  char buf[128];
  for (int i = 0; i < 12 && line(buf, sizeof buf); ++i) {
    if (!strcmp(buf, text)) return 1;
    if (!strcmp(buf, "ERROR") || !strcmp(buf, "FAIL")) break;
  }
  return 0;
}

// Read the actual frame count. The TCP data may end before the requested
// chunk, or contain CR, LF, NUL, commas and complete AT result codes.
static int frame(unsigned char *dst, unsigned want) {
  char cmd[48];
  snprintf(cmd, sizeof cmd, "AT+CIPRECVDATA=%u\r\n", want);
  if (!send(cmd)) return -1;
  const char *prefix = "+CIPRECVDATA:";
  unsigned i = 0;
  for (unsigned n = 0; n < 256 && prefix[i]; ++n) {
    int c = receive();
    if (c < 0) return -1;
    i = c == prefix[i] ? i + 1 : c == '+';
  }
  if (prefix[i]) return -1;
  unsigned count = 0;
  for (i = 0; i < 4; ++i) {
    int c = receive();
    if (c == ',') break;
    if (c < '0' || c > '9') return -1;
    count = 10 * count + (c - '0');
  }
  if (!count || count > want || i == 4) return -1;
  for (i = 0; i < count; ++i) {
    int c = receive();
    if (c < 0) return -1;
    dst[i] = c;
  }
  return expect("OK") ? (int)count : -1;
}

static int available(void) {
  char buf[80];
  if (!send("AT+CIPRECVLEN?\r\n")) return -1;
  for (int i = 0; i < 8 && line(buf, sizeof buf); ++i) {
    if (!strcmp(buf, "ERROR") || !strcmp(buf, "CLOSED")) break;
    if (strncmp(buf, "+CIPRECVLEN:", 12)) continue;
    unsigned len = 0;
    char *p = buf + 12;
    if (*p < '0' || *p > '9') return -1;
    do {
      len = 10 * len + (*p++ - '0');
      if (len > sizeof wire) return -1;
    } while (*p >= '0' && *p <= '9');
    // ESP-AT can print unused link slots even with CIPMUX=0. Require
    // every trailing slot to be empty or zero, never another active link.
    while (*p) {
      if (*p++ != ',') return -1;
      if (*p == '0') ++p;
    }
    return expect("OK") ? (int)len : -1;
  }
  return -1;
}

static unsigned char *download(void) {
  if (!send("AT+CIPRECVTYPE=1\r\n") || !expect("OK") ||
      !send(SEND "\r\n") || !expect("OK")) return NULL;
  int c = receive();
  for (int n = 0; n < 8 && (c == '\n' || c == '\r' || c == ' '); ++n) c = receive();
  if (c != '>' || !send(REQUEST) || !expect("SEND OK")) return NULL;

  unsigned length = 0, offset = 0, idle = 0;
  while (length < sizeof wire) {
    int pending = available();
    if (pending < 0 || ++idle > 80) return NULL;
    if (!pending) continue;
    idle = 0;
    if ((unsigned)pending > sizeof wire - length) return NULL;
    unsigned want = pending > 128 ? 128 : (unsigned)pending;
    int got = frame(wire + length, want);
    if (got < 1) return NULL;
    unsigned start = length;
    length += got;
    if (!offset) {
      for (unsigned i = start; i < length; ++i) {
        if (i >= 3 && !memcmp(wire + i - 3, "\r\n\r\n", 4)) {
          if (i < 12 || i >= HEAD || (memcmp(wire, "HTTP/1.0 200 ", 13) &&
                                       memcmp(wire, "HTTP/1.1 200 ", 13))) return NULL;
          offset = i + 1;
          break;
        }
      }
      if (!offset && length >= HEAD) return NULL;
    }
    // Exact expected size and digest are embedded in the trusted ELF.
    if (offset && length >= offset + BODY_SIZE)
      return length == offset + BODY_SIZE ? wire + offset : NULL;
  }
  return NULL;
}

static int publish(unsigned char *body) {
  if (mkdir(CACHE, 0755) && errno != EEXIST) return 0;
  if (mkdir(DEST, 0755)) return 0;
  // Publish metadata last so the client never sees a metadata-only package.
  if (create_verified(ARCHIVE, body + META_SIZE, BODY_SIZE - META_SIZE)) {
    if (create_verified(META, body, META_SIZE)) return 1;
    if (unlink(ARCHIVE)) puts("Check " ARCHIVE);
  }
  if (rmdir(DEST)) puts("Check " DEST);
  return 0;
}

int main(void) {
  unsigned char old = in(SCR);
  out(SCR, 0x5a);
  int ok = in(SCR) == 0x5a;
  out(SCR, 0xa5);
  ok = ok && in(SCR) == 0xa5;
  out(SCR, old);
  if (!ok) {
    puts("COM2 absent");
    return 1;
  }
  out(LCR, 0x83);
  out(DATA, 15);
  out(IER, 0);
  out(LCR, 3);
  out(IER, 0);
  out(MCR, 0);
  out(FCR, 7);
  if (!send("AT\r\n") || !expect("OK") || !send(START "\r\n") || !expect("CONNECT")) {
    puts("Mirror connection failed");
    return 1;
  }
  // Once CONNECT is observed we own this socket even if its final OK is lost.
  int started = expect("OK");
  unsigned char *body = started ? download() : NULL;
  // HTTP/1.0 may already have closed the socket.
  if (send("AT+CIPCLOSE\r\n")) expect("OK");
  if (!body) {
    puts(started ? "Mirror transfer failed" : "Mirror connection failed");
    return 1;
  }
  if (!matches_sha256(body, BODY_SIZE, pin)) {
    puts("Mirror digest mismatch");
    return 1;
  }
  if (!publish(body)) {
    puts("Source cache refused");
    return 1;
  }
  puts("Cached " BASE " SHA256 OK");
  return 0;
}
