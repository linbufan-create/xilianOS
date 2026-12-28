// SPDX-License-Identifier: GPL-3.0-only
// Linux i386 poll/select for one pipe, console and local VFS descriptors.
// Only an infinite wait can switch tasks. No timer, signals or IRQ polling.
#include "linux_poll.h"
#include "linux_fs.h"
#include "linux_memory.h"
#include <string.h>

enum {
  OLD_SELECT = 82, NEW_SELECT = 142, POLL = 168, PSELECT = 308, PPOLL = 309,
  PSELECT64 = 413, PPOLL64 = 414, CONSOLE_INPUT = 0x8000,
  READ_END = LP_READ | LP_HUP, WRITE_END = LP_WRITE | LP_ERR
};

struct pollfd32 { int fd; uint16_t events, revents; };
_Static_assert(sizeof(struct pollfd32) == 8 && LINUX_FD_COUNT == 32, "i386 fd ABI");

int linux_is_mux(unsigned nr) {
  // Avoid variable bit tests on the compact CPU.
  volatile unsigned call = nr;
  return call == POLL || call == NEW_SELECT || call == OLD_SELECT ||
         call == PPOLL || call == PSELECT || call == PPOLL64 || call == PSELECT64;
}

int linux_mux_ready(unsigned watch, int buffered) {
  return (watch & linux_pipe_events()) || ((watch & CONSOLE_INPUT) && buffered);
}

struct scan {
  uint32_t heap;
  int buffered;
  unsigned pipe, watch;
};

// A sleeping task still pins its endpoints. A single union of their
// requested bits is sufficient to decide when to recheck its guest arrays.
static unsigned check(struct scan *s, int fd, unsigned requested) {
  int raw = linux_resolve(fd);
  if (raw < 0) return LP_NVAL;
  if (linux_pipe_end(raw)) {
    unsigned mask = requested & (raw == LINUX_PIPE_R ? READ_END : WRITE_END);
    s->watch |= mask;
    return mask & s->pipe;
  }
  if (!raw) {
    if (requested & LP_READ) s->watch |= CONSOLE_INPUT;
    return s->buffered ? requested & LP_READ : 0;
  }
  if (raw < 3) return requested & LP_WRITE;
  // Local files, directories and synchronous devices use default_poll.
  return requested & (LP_READ | LP_WRITE);
}

static int poll32(struct scan *s, uint32_t ptr, unsigned count, int timeout) {
  if (count > LINUX_FD_COUNT) return -22;
  struct pollfd32 entries[LINUX_FD_COUNT];
  unsigned size = count * sizeof *entries;
  if (!linux_buffer_valid(s->heap, ptr, size)) return -14;
  if (size) memcpy(entries, (void *)ptr, size);
  int ready = 0;
  for (unsigned i = 0; i < count; ++i) {
    struct pollfd32 *p = &entries[i];
    p->revents = p->fd < 0 ? 0 : check(s, p->fd, p->events | LP_ERR | LP_HUP);
    if (p->revents) ++ready;
  }
  if (!ready && timeout) return timeout < 0 ? -11 : -95;
  if (size) memcpy((void *)ptr, entries, size);
  return ready;
}

static int select32(struct scan *s, unsigned n, const uint32_t *sets, int timeout) {
  if (n > LINUX_FD_COUNT) return -22;
  uint32_t in[3] = {0}, out[3] = {0};
  for (unsigned i = 0; i < 3; ++i) {
    if (!n || !sets[i]) continue;
    if (!linux_buffer_valid(s->heap, sets[i], 4)) return -14;
    memcpy(&in[i], (void *)sets[i], 4);
  }
  int ready = 0;
  uint32_t bit = 1;
  for (unsigned fd = 0; fd < n; ++fd, bit <<= 1) {
    if (!((in[0] | in[1] | in[2]) & bit)) continue;
    // Match Linux fs/select.c. No descriptor generates priority data.
    unsigned rd = (in[0] & bit) ? LP_READ | LP_HUP | LP_ERR : 0;
    unsigned wr = (in[1] & bit) ? LP_WRITE | LP_ERR : 0;
    unsigned events = check(s, fd, rd | wr);
    if (events & LP_NVAL) return -9;
    if (events & rd) { out[0] |= bit; ++ready; }
    if (events & wr) { out[1] |= bit; ++ready; }
  }
  if (!ready && timeout) return timeout < 0 ? -11 : -95;
  for (unsigned i = 0; i < 3; ++i)
    if (n && sets[i]) memcpy((void *)sets[i], &out[i], 4);
  return ready;
}

// Preserve the user's deadline. With no elapsed-time source we can
// report immediate events but cannot sleep for a finite interval.
static int duration(unsigned nr, uint32_t heap, uint32_t addr) {
  if (!addr) return -1;
  int wide = nr == PPOLL64 || nr == PSELECT64;
  uint32_t time[4];
  unsigned size = wide ? 16 : 8;
  if (!linux_buffer_valid(heap, addr, size)) return -14;
  memcpy(time, (void *)addr, size);
  if ((int)time[wide] < 0) return -22;
  uint32_t sub = time[wide ? 2 : 1];
  if (nr == OLD_SELECT || nr == NEW_SELECT) {
    if ((int)sub < 0) return -22;
  } else if (sub >= 1000000000u) return -22;
  // i386 time64 reserves the high word of tv_nsec for padding.
  // Validate all 16 bytes above, but ignore that word as Linux does.
  return sub || time[0] || (wide && time[1]);
}

int linux_mux(unsigned nr, uint32_t a, uint32_t b, uint32_t c, uint32_t d,
              uint32_t e, uint32_t f, uint32_t heap, int buffered, unsigned *watch) {
  struct scan scan = {heap, buffered, linux_pipe_events(), 0};
  int rc;
  if (nr == POLL) {
    rc = poll32(&scan, a, b, (int)c);
  } else if (nr == PPOLL || nr == PPOLL64) {
    if (d) return -95; // No temporary signal mask.
    int timeout = duration(nr, heap, c);
    if (timeout < -1) return timeout;
    rc = poll32(&scan, a, b, timeout);
  } else {
    uint32_t args[5] = {a, b, c, d, e};
    if (nr == OLD_SELECT) {
      if (!linux_buffer_valid(heap, a, sizeof args)) return -14;
      memcpy(args, (void *)a, sizeof args);
    } else if (nr != NEW_SELECT && f) {
      uint32_t sig[2];
      if (!linux_buffer_valid(heap, f, sizeof sig)) return -14;
      memcpy(sig, (void *)f, sizeof sig);
      if (sig[0]) return -95;
    }
    int timeout = duration(nr, heap, args[4]);
    if (timeout < -1) return timeout;
    rc = select32(&scan, args[0], args + 1, timeout);
  }
  *watch = scan.watch;
  return rc;
}
