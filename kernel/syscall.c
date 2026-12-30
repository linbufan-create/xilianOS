// SPDX-License-Identifier: GPL-3.0-only
// Single active application. No hardware isolation on this CPU.
#include "console.h"
#include "video.h"
#include "syscall.h"
#include "elf32.h"
#include "vfs.h"
#include "path.h"
#include "linux_fs.h"
#include "linux_memory.h"
#include "linux_poll.h"
#include "linux_tls.h"
#include "linux_stack.h"
#include "tn20.h"
#include "../apps/syscall.h"
#include <string.h>

static uint32_t heap_base, heap_end;
static char guest_cwd[XOS_PATH_MAX];
// A variable-index bit mask can compile to BT, absent on the compact core.
static uint8_t closed[3];
static char line[64];
static unsigned pos, used;

#ifndef XOS_NO_EXECVE
// Only the running task owns the application address range. The other
// task sleeps in its original int 0x80 frame, never on the kernel stack.
struct task {
  uint32_t base, end, frame, ebx, esi, edi;
  unsigned nr, b, c, need;
  char cwd[XOS_PATH_MAX];
};
static struct task peer;
// Total vector length or the event mask needed to wake a poll/select.
static unsigned stall_key;
static int paired; // Child PID until exit, even when the parent is running.
uint32_t linux_frame; // Written in syscall_gate before switching stacks.
int linux_child; // Running child PID, also tested by the assembly exit gate.
static int last_pid, zombie, exit_status;
#else
enum { linux_child = 0, paired = 0, zombie = 0 };
#endif

// Read by the assembly exit path. Every launch explicitly sets the ABI.
int linux_mode;
void syscall_begin(uint32_t end, int linux_abi) {
  linux_mode = linux_abi;
#ifndef XOS_NO_EXECVE
  linux_child = paired = zombie = 0;
  last_pid = 1;
#endif
  memcpy(guest_cwd, shell_cwd, path_size(shell_cwd));
  if (linux_mode) {
    linux_fd_begin();
    linux_maps_begin();
  }
  heap_base = heap_end = (end + 15u) & ~15u;
  memset(closed, 0, sizeof closed);
  pos = used = 0;
}

static int valid(uint32_t p, unsigned n) {
  if (linux_mode) return linux_buffer_valid(heap_end, p, n);
  if (!n) return 1;
  if (p < APP_BASE || p >= LINUX_STACK_TOP) return 0;
  if (p >= APP_LIMIT) return n <= LINUX_STACK_TOP - p;
  return p < heap_end && n <= heap_end - p;
}

#ifdef XOS_PC
extern int pc_epoch(uint32_t *seconds);

// Linux i386 time, gettimeofday, clock_gettime and clock_gettime64.
static int realtime(unsigned nr, uint32_t a, uint32_t b) {
  uint32_t out[4] = {0};
  if (nr == 265 || nr == 403) {
    if (a != 0) return -22; // Only CLOCK_REALTIME.
    a = b;
    if (!a) return -14;
  }
  unsigned bytes = nr == 13 ? 4 : nr == 403 ? 16 : 8;
  if ((a && !valid(a, bytes)) || (nr == 78 && b && !valid(b, 8))) return -14;
  int rc = pc_epoch(out);
  if (rc) return rc;
  if (nr != 403 && out[0] > 0x7fffffffu) return -75;
  if (a) memcpy((void *)a, out, bytes);
  if (nr == 78 && b) memset((void *)b, 0, 8);
  return nr == 13 ? (int)out[0] : 0;
}
#endif

static int input(char *buf, unsigned count) {
  if (pos == used) {
    pos = used = 0;
    console_read_prompt();
    for (;;) {
      int c = tn20_getc();
      if (!used && c == 4) return 0;
      if (c == '\r' || c == '\n') break;
      if (used < sizeof line - 1) {
        line[used++] = (char)c;
#ifdef XOS_PC
        if (c >= 32 && c < 127) tn20_putc(c);
#else
        if (c >= 32 && c < 127) screen_putc(c);
#endif
      }
    }
#ifdef XOS_PC
    tn20_puts("\r\n");
#else
    screen_putc('\n');
#endif
    line[used++] = '\n';
  }
  if (count > used - pos) count = used - pos;
  memcpy(buf, line + pos, count);
  pos += count;
  return (int)count;
}

static int transfer(unsigned nr, unsigned fd, uint32_t buf, unsigned len) {
  if (linux_mode && linux_pipe_end(fd)) {
    if (linux_pipe_check(fd, nr == XOS_WRITE, 0)) return -9;
    if (!valid(buf, len)) return -14;
    return linux_pipe_io(fd, nr == XOS_WRITE, (void *)buf, len);
  }
  if (fd < 3 && closed[fd]) return -9;
  if (nr == XOS_WRITE && (!fd || (fd >= 3 && !fs_active(fd)))) return -9;
  if (nr == XOS_READ && fd && !fs_active(fd)) return -9;
  if (!valid(buf, len)) return -14;
  if (fd >= 3 && nr == XOS_WRITE) return fs_write(fd, (const void *)buf, len);
  if (!len) return 0;
  if (nr == XOS_READ)
    return fd ? fs_read(fd, (void *)buf, len) : input((char *)buf, len);
  console_write((const char *)buf, len);
  return (int)len;
}

struct iovec32 { uint32_t base, len; };
static int vector_io(int write, unsigned fd, uint32_t addr, unsigned count) {
  // A read may overwrite later iovecs. Snapshot the table before doing I/O.
  // ELF staging and shell screen commands are idle while the single guest
  // executes. Reuse that space to keep the compact kernel below FILE_BASE.
  enum { MAX_IOV = 1024 };
  _Static_assert(FILE_BASE % _Alignof(struct iovec32) == 0, "iovec alignment");
  _Static_assert(MAX_IOV * sizeof(struct iovec32) <= ELF_STAGE_BYTES, "iovec staging");
  _Static_assert(FILE_BASE + ELF_STAGE_BYTES <= APP_BASE, "guest buffers above staging");
  struct iovec32 *vec = (struct iovec32 *)FILE_BASE;
  int raw = linux_resolve(fd);
  if (raw < 0) return raw;
  if (linux_pipe_end(raw)) {
    if (linux_pipe_check(raw, write, 0)) return -9;
  } else if (raw < 3) {
    if ((write && raw == 0) || (!write && raw != 0)) return -9;
  } else {
    struct file *file = fs_file(raw);
    if (!file || (write ? !(file->flags & 3) : (file->flags & 3) == XOS_O_WRONLY))
      return -9;
    if (file->flags == XOS_O_DIRECTORY) return -21;
  }
  if (count > MAX_IOV) return -22;
  if (!count) return 0;
  unsigned bytes = count * sizeof vec[0];
  if (!valid(addr, bytes)) return -14;
  memcpy(vec, (const void *)addr, bytes);
  unsigned total = 0;
  for (unsigned i = 0; i < count; ++i) {
    if (vec[i].len > INT32_MAX - total) return -22;
    total += vec[i].len;
  }
  if (linux_pipe_end(raw)) {
    for (unsigned i = 0; i < count; ++i)
      if (!valid(vec[i].base, vec[i].len)) return -14;
#ifndef XOS_NO_EXECVE
    stall_key = total;
#endif
    int rc = linux_pipe_check(raw, write, total);
    if (rc) return rc;
    // A large writev may be short. Clip the prefix as a single request
    // so an iovec boundary never turns it into two atomic writes.
    if (write && total > LINUX_PIPE_SIZE) {
      unsigned room = LINUX_PIPE_SIZE - linux_pipe_bytes();
      for (unsigned i = 0; i < count; ++i) {
        if (vec[i].len > room) vec[i].len = room;
        room -= vec[i].len;
      }
    }
  }
  int done = 0;
  for (unsigned i = 0; i < count; ++i) {
    if (!vec[i].len) continue;
    int n = transfer(write ? XOS_WRITE : XOS_READ, raw, vec[i].base, vec[i].len);
    if (n < 0) return done ? done : n;
    done += n;
    if ((unsigned)n < vec[i].len || (!raw && pos == used)) break;
  }
  return done;
}

static int uname32(uint32_t addr) {
  static const char fields[6][65] = {
    "XilianOS", "xilian", "0.3-dev", "Xilian-32", "i386", ""
  };
  if (!valid(addr, sizeof fields)) return -14;
  memcpy((void *)addr, fields, sizeof fields);
  return 0;
}

// Both soft and hard limits reflect the fixed single-task layout.
static int get_limit(unsigned resource, uint32_t addr, int wide) {
  uint32_t value;
  switch (resource) {
    case 3: value = LINUX_STACK_TOP - APP_LIMIT; break; // RLIMIT_STACK
    case 7: value = LINUX_FD_COUNT; break; // RLIMIT_NOFILE
    case 9: value = LINUX_STACK_TOP - APP_BASE; break; // RLIMIT_AS
    default: return -22;
  }
  if (wide && !addr) return 0; // prlimit64 can omit both pointers
  uint32_t pair[4] = {value, wide ? 0 : value, value, 0};
  unsigned bytes = wide ? 16 : 8;
  if (!valid(addr, bytes)) return -14;
  memcpy((void *)addr, pair, bytes);
  return 0;
}

// Validate the whole user string before any filesystem operations.
static int user_path(uint32_t addr) {
  for (unsigned i = 0; i < XOS_PATH_INPUT; ++i) {
    if (!valid(addr + i, 1)) return -14;
    if (!((const char *)addr)[i]) return i ? 0 : -2;
  }
  return -36;
}

enum { LINUX_CHMOD = 15, LINUX_ACCESS = 33 };

static int file_call(unsigned nr, unsigned dirfd, uint32_t addr,
                     unsigned b, unsigned c, unsigned stat_bytes) {
  if (nr == XOS_STAT && !valid(b, stat_bytes)) return -14;
  int rc = user_path(addr);
  if (rc) return rc;
  const char *name = (const char *)addr;
  // Native applications use the original raw mount rules, including
  // rejection of dot components in RAMFS. Only Linux inherits shell paths.
  const char *path = name;
  char resolved[XOS_PATH_MAX];
  if (linux_mode) {
    const char *base;
    rc = linux_path_base(dirfd, name, guest_cwd, &base);
    if (!rc) rc = path_resolve(base, name, resolved);
    if (rc) return rc;
    path = resolved;
    if (nr == LINUX_CHMOD) return linux_chmod(path, 0, b);
    if (nr == LINUX_ACCESS) return linux_access(path, 0, b);
    if (nr == XOS_STAT) return linux_stat(path, 0, (void *)b, stat_bytes == 96);
    if (nr == XOS_OPEN) return linux_open(path, b, c);
    if (nr == XOS_MKDIR) return linux_mkdir(path, b);
    if (nr == XOS_UNLINK && xos_ram_path(path))
      return ram_unlink(path[4] ? path + 4 : "/");
  }
  if (nr == XOS_STAT) return fs_stat(path, (struct xos_stat *)b);
  if (nr == XOS_MKDIR) return fs_mkdir(path);
  if (nr == XOS_RMDIR) {
    const char *suspended = NULL;
#ifndef XOS_NO_EXECVE
    if (paired) suspended = peer.cwd;
#endif
    return path_rmdir(guest_cwd, name, path, suspended);
  }
  if (nr == XOS_UNLINK) return fs_remove(path, 0);
  return fs_open(path, b);
}

enum { AT_SYMLINK_NOFOLLOW = 0x100, AT_REMOVEDIR = 0x200, AT_EACCESS = 0x200,
       AT_EMPTY_PATH = 0x1000 };

// Linux v6.12 fs/open.c, do_faccessat. Real and effective IDs coincide.
// The VFS has no symlinks, so AT_SYMLINK_NOFOLLOW needs no extra lookup.
static int access_at(unsigned dirfd, uint32_t addr, unsigned mode, unsigned flags) {
  if ((mode & ~7u) || (flags & ~(AT_EACCESS | AT_SYMLINK_NOFOLLOW | AT_EMPTY_PATH)))
    return -22;
  if (flags & AT_EMPTY_PATH) {
    if (!valid(addr, 1)) return -14;
    if (!*(const char *)addr)
      return linux_access(dirfd == LINUX_AT_FDCWD ? guest_cwd : NULL, dirfd, mode);
  }
  return file_call(LINUX_ACCESS, dirfd, addr, mode, 0, 0);
}

static int stat_at(unsigned dirfd, uint32_t addr, uint32_t buf, unsigned flags) {
  // No symlinks in this VFS. With an empty string use the open object
  // directly, even if it is a regular file that has since been unlinked.
  if (flags & ~(AT_SYMLINK_NOFOLLOW | AT_EMPTY_PATH)) return -22;
  if (flags & AT_EMPTY_PATH) {
    if (!valid(addr, 1)) return -14;
    if (!*(const char *)addr) {
      if (!valid(buf, 96)) return -14;
      return linux_stat(dirfd == LINUX_AT_FDCWD ? guest_cwd : NULL, dirfd, (void *)buf, 1);
    }
  }
  return file_call(XOS_STAT, dirfd, addr, buf, 0, 96);
}

static int rename_at(unsigned oldfd, uint32_t a, unsigned newfd, uint32_t b) {
  const char *from = (const char *)a, *to = (const char *)b;
  const char *src, *dst;
  int rc = user_path(a);
  if (!rc) rc = user_path(b);
  if (!rc) rc = linux_path_base(oldfd, from, guest_cwd, &src);
  if (!rc) rc = linux_path_base(newfd, to, guest_cwd, &dst);
  return rc ? rc : path_renameat(src, from, dst, to);
}

#ifndef XOS_NO_EXECVE
extern _Noreturn void app_replace(uint32_t entry, uint32_t sp);
extern _Noreturn void app_resume(uint32_t frame, uint32_t ebx, uint32_t esi,
                                 uint32_t edi, int result);

// Save only the registers outside the frame and the pending request.
// EBP, return PC, EDX, ECX, EIP, CS and EFLAGS are in the guest snapshot.
static void suspend(unsigned nr, unsigned a, unsigned b, unsigned c,
                    unsigned d, unsigned e) {
  peer.base = heap_base;
  peer.end = heap_end;
  peer.frame = linux_frame;
  peer.ebx = a;
  peer.esi = d;
  peer.edi = e;
  peer.nr = nr;
  peer.b = b;
  peer.c = c;
  peer.need = nr == XOS_READ || nr == XOS_WRITE ? c : stall_key;
  memcpy(peer.cwd, guest_cwd, sizeof peer.cwd);
}

static int fork32(uint32_t ebx, uint32_t esi, uint32_t edi) {
  if (paired || zombie) return -11;
  if (!valid(linux_frame, 7 * sizeof(uint32_t))) return -14;
  int rc = linux_maps_fork(heap_end);
  if (rc) return rc;
  suspend(2, ebx, 0, 0, esi, edi);
  linux_fds_fork();
  linux_tls_fork();
  last_pid = last_pid == 32767 ? 2 : last_pid + 1;
  linux_child = paired = last_pid;
  return 0;
}

static int wait32(int pid, uint32_t status, unsigned options, uint32_t usage) {
  if (options & ~(1u | 2u | 8u)) return -22;
  int child = paired ? paired : zombie;
  if (linux_child || !child || (pid != -1 && pid != 0 && pid != child)) return -10;
  if (usage) return -95;
  if (paired && (options & 1)) return 0;
  if (status && !valid(status, sizeof exit_status)) return -14;
  if (paired) return -11; // Internal stall, handled below.
  if (status) memcpy((void *)status, &exit_status, sizeof exit_status);
  zombie = 0;
  return child;
}

static int io32(unsigned nr, unsigned fd, unsigned buf, unsigned len) {
  if (nr >= 145) return vector_io(nr == 146, fd, buf, len);
  int raw = linux_resolve(fd);
  return raw < 0 ? raw : transfer(nr, raw, buf, len);
}

static _Noreturn void resume(const struct task *next) {
  heap_base = next->base;
  heap_end = next->end;
  memcpy(guest_cwd, next->cwd, sizeof guest_cwd);
  int rc = 0;
  if (next->nr == 2) rc = last_pid;
  else if (next->nr == 7 || next->nr == 114)
    rc = wait32((int)next->ebx, next->b, next->c, next->nr == 114 ? next->esi : 0);
  else if (linux_is_mux(next->nr))
    // Any optional signal mask was checked before suspension and was null.
    rc = linux_mux(next->nr, next->ebx, next->b, next->c, next->esi, next->edi,
                   0, heap_end, pos < used, &stall_key);
  else if (next->nr != 158)
    rc = io32(next->nr, next->ebx, next->b, next->c);
  app_resume(next->frame, next->ebx, next->esi, next->edi, rc);
}

_Noreturn void linux_child_exit(unsigned code) {
  linux_fds_resume();
  linux_tls_resume();
  linux_maps_resume(peer.end);
  exit_status = (code & 255) << 8;
  zombie = linux_child;
  linux_child = paired = 0;
  resume(&peer);
}

static int runnable(void) {
  if (!paired || peer.nr == 7 || peer.nr == 114) return 0;
  if (peer.nr == 2 || peer.nr == 158) return 1;
  if (linux_is_mux(peer.nr)) return linux_mux_ready(peer.need, pos < used);
  int write = peer.nr == XOS_WRITE || peer.nr == 146;
  return linux_pipe_check(write ? LINUX_PIPE_W : LINUX_PIPE_R, write, peer.need) != -11;
}

static int handoff(unsigned nr, unsigned a, unsigned b, unsigned c,
                   unsigned d, unsigned e) {
  // No timer or third task to break a deadlock. Yield remains a no-op
  // without a runnable peer. A stalled pipe or wait reports EAGAIN.
  if (!runnable()) return nr == 158 ? 0 : -11;
  if (!valid(linux_frame, 7 * sizeof(uint32_t))) return -14;
  struct task next;
  memcpy(&next, &peer, sizeof next);
  int rc = linux_maps_switch(heap_end, next.end, linux_child);
  if (rc) return rc;
  suspend(nr, a, b, c, d, e);
  linux_fds_switch();
  linux_tls_switch();
  linux_child = linux_child ? 0 : paired;
  resume(&next);
}

// Pointer vectors may be unaligned and can straddle a mapping boundary.
// Cap total scanning as well as the final page including auxv and strings.
static int exec_vector(uint32_t address, const char **out, unsigned *budget) {
  if (!address) return 0;
  for (unsigned i = 0; ; ++i, address += 4) {
    uint32_t p;
    if (!valid(address, 4)) return -14;
    memcpy(&p, (const void *)address, 4);
    if (!p) return (int)i;
    if (i == LINUX_VECTOR_MAX) return -7;
    out[i] = (const char *)p;
    do {
      if (!*budget) return -7;
      --*budget;
      if (!valid(p, 1)) return -14;
    } while (*(const char *)p++);
  }
}

// RAMFS is the executable mount. Use a temporary reference so an image
// change does not need a free guest descriptor or disturb a shared offset.
static int exec_image(const char *path, struct elf32_info *info) {
  int rc = linux_access(path, 0, 1);
  if (rc < 0) return rc;
  if (!ram_executable(path)) return -13;
  struct file file = {0};
  rc = ram_ops.open(&file, path+4);
  if (rc) return rc;
  for (unsigned fd = 3; fd < 7; ++fd) {
    struct file *other = fs_file(fd);
    if (other && other->ops == &ram_ops && other->object == file.object && (other->flags & 3))
      rc = -26; // ETXTBSY, including writers that would close on exec
  }
  unsigned size = ram_ops.size(&file);
  unsigned stage = elf32_stage(size);
  // The old heap and all mmap pages must survive every validation failure.
  if (!rc && (stage == 0 || (stage >= APP_BASE &&
      (stage < heap_end || !linux_can_grow(stage, APP_LIMIT))))) rc = -12;
  if (!rc && ram_ops.read(&file, (void *)stage, size) != (int)size) rc = -5;
  ram_ops.close(&file);
  if (rc) return rc;
  int mode = ELF32_LINUX;
#ifndef XOS_PC
  if (compact_tls_available()) mode = ELF32_LINUX_TLS;
#endif
  unsigned limit = paired ? LINUX_SAVE_BASE : APP_LIMIT;
  return elf32_prepare_below((const uint8_t *)stage, size, (uint8_t *)APP_BASE,
                             info, mode, limit) ? -8 : 0;
}

static int execve32(uint32_t name, uint32_t args, uint32_t env) {
  int rc = user_path(name);
  if (rc) return rc;
  char path[XOS_PATH_MAX];
  rc = path_resolve(guest_cwd, (const char *)name, path);
  if (rc) return rc;
  const char *argv[LINUX_VECTOR_MAX], *envp[LINUX_VECTOR_MAX];
  unsigned budget = LINUX_PAGE_SIZE;
  int argc = exec_vector(args, argv, &budget);
  if (argc < 0) return argc;
  if (!argc) argv[argc++] = "";
  int envc = exec_vector(env, envp, &budget);
  if (envc < 0) return envc;

  // Both kernel stacks are 64 KiB. The old interrupt frame and arguments
  // may occupy the live guest stack page until the final image check.
  uint32_t page[LINUX_PAGE_SIZE / 4];
  struct linux_initial plan;
  if (!linux_stack_plan(&plan, page, argc, argv, envc, envp, (const char *)name)) return -7;
  struct elf32_info info;
  rc = exec_image(path, &info);
  if (rc) return rc;

  // Committed. No further guest pointer access or return to the old EIP.
  linux_stack_bind(&plan, &info);
  memcpy((void *)LINUX_STACK_PAGE, page, sizeof page);
  linux_fs_exec();
  linux_tls_reset();
  linux_maps_begin();
  if (paired) linux_maps_reserve();
  heap_base = heap_end = (info.end + 15u) & ~15u;
  app_replace(info.entry, plan.sp);
}
#endif

// exit is handled directly in the gate to abandon the entire application stack.
int syscall_dispatch(unsigned nr, uint32_t a, uint32_t b, uint32_t c,
                     uint32_t d, uint32_t e, uint32_t f) {
  unsigned stat_bytes = sizeof(struct xos_stat);
  if (linux_mode) {
    // Split getuid from the sparse credential cases. A combined switch
    // compiles to BT, unavailable on the compact CPU.
    volatile unsigned legacy_nr = nr;
    if (legacy_nr == 24) return LINUX_ID;
#ifndef XOS_NO_EXECVE
    if (legacy_nr == 42 || legacy_nr == 331) {
      if (!valid(a, 2 * sizeof(int))) return -14;
      return linux_pipe((void *)a, nr == 331 ? b : 0);
    }
    if (legacy_nr == 2) return fork32(a, d, e);
    if (linux_is_mux(nr)) {
      int rc = linux_mux(nr, a, b, c, d, e, f, heap_end, pos < used, &stall_key);
      return rc == -11 ? handoff(nr, a, b, c, d, e) : rc;
    }
    if (legacy_nr == 158) return handoff(nr, a, b, c, d, e);
    if (legacy_nr == 7 || legacy_nr == 114) {
      int rc = wait32((int)a, b, c, nr == 114 ? d : 0);
      return rc == -11 ? handoff(nr, a, b, c, d, e) : rc;
    }
    if (legacy_nr == 11) return execve32(a, b, c);
#endif
    switch (nr) {
#ifdef XOS_PC
      case 13: case 78: case 265: case 403: return realtime(nr, a, b);
#endif
      case 65: return 1; // pgrp
      // set_tid_address never writes on registration. There is no other
      // task sharing the address space to wake or clear a TID for on exit.
      case 20: case 224: case 258: return linux_child ? linux_child : 1;
      case 60: return linux_umask(a);
      case 64: return linux_child ? 1 : 0;
      case 132: case 147: // getpgid, getsid
        return a <= 1 || a == (unsigned)paired || a == (unsigned)zombie ? 1 : -3;
      case 47: case 49: case 50:
      case 199: case 200: case 201: case 202: return LINUX_ID;
      case 12: { // chdir
        int rc = user_path(a);
        return rc ? rc : path_cd(guest_cwd, (const char *)a);
      }
      case LINUX_CHMOD: return file_call(LINUX_CHMOD, LINUX_AT_FDCWD, a, b, 0, 0);
      case 94: return linux_chmod(NULL, a, b); // fchmod
      case LINUX_ACCESS: return access_at(LINUX_AT_FDCWD, a, b, 0);
      case 133: return linux_fchdir(a, guest_cwd);
      case 38: { // rename, regular files within RAMFS only
        int rc = user_path(a);
        if (!rc) rc = user_path(b);
        return rc ? rc : path_rename(guest_cwd, (const char *)a, (const char *)b);
      }
      case 295: return file_call(XOS_OPEN, a, b, c, d, 0); // openat
      case 296: return file_call(XOS_MKDIR, a, b, c, 0, 0); // mkdirat, same modes as mkdir
      case 300: return stat_at(a, b, c, d); // fstatat64
      case 301: // unlinkat
        if (c & ~AT_REMOVEDIR) return -22;
        return file_call(c ? XOS_RMDIR : XOS_UNLINK, a, b, 0, 0, 0);
      case 302: return rename_at(a, b, c, d);
      case 306: return file_call(LINUX_CHMOD, a, b, c, 0, 0); // raw fchmodat
      case 307: return access_at(a, b, c, 0); // raw faccessat takes three arguments
      case 439: return access_at(a, b, c, d); // faccessat2
      case 183: { // getcwd returns the number of bytes including the terminating NUL.
        unsigned n = path_size(guest_cwd);
        if (n > b) return -34;
        if (!valid(a, n)) return -14;
        memcpy((void *)a, guest_cwd, n);
        return (int)n;
      }
      case 122: return uname32(a);
      case 76: case 191: return get_limit(a, b, 0);
      case 340: // prlimit64(pid, resource, new_limit, old_limit)
        if (a > 1 && a != (unsigned)paired && a != (unsigned)zombie) return -3;
        if (c) return -95;
        return get_limit(b, d, 1);
      case 243: return linux_set_thread_area(heap_end, a);
      case 244: return linux_get_thread_area(heap_end, a);
      case 91: return linux_munmap(heap_end, a, b);
#ifdef XOS_NO_EXECVE
      case 192: return linux_mmap2(heap_end, a, b, c, d, (int)e, f);
#else
      case 90: return linux_old_mmap(heap_end, a);
      case 163: return linux_mremap(heap_end, a, b, c, d);
      case 192: return linux_map(heap_end, a, b, c, d, (int)e, f);
#endif
      case 180: case 181: // pread64/pwrite64 use ESI:low, EDI:high on i386.
        return linux_positioned(a, nr == 181, valid(b, c) ? (void *)b : NULL, c, d, e);
#ifndef XOS_NO_EXECVE
      case 145: case 146: case XOS_READ: case XOS_WRITE: {
        int rc = io32(nr, a, b, c);
        if (rc == -11 && paired) {
          int raw = linux_resolve(a);
          if (linux_pipe_end(raw) && !linux_pipe_nonblock(raw))
            return handoff(nr, a, b, c, d, e);
        }
        return rc;
      }
#else
      case 145: case 146: return vector_io(nr == 146, a, b, c);
#endif
      case 41: case 63: case 330: return linux_dup(a, b, c, nr);
      case 55: case 221: return linux_fcntl(a, b, c);
      case XOS_CLOSE: return linux_close(a);
      case XOS_LSEEK: return linux_seek(a, (int)b, c);
      case 140: { // _llseek: high, low, result pointer, whence
        if (linux_resolve(a) < 0) return -9;
        if (!valid(d, 8)) return -14;
        if (b != (c & 0x80000000u ? 0xffffffffu : 0)) return -75;
        int result = linux_seek(a, (int)c, e);
        if (result < 0) return result;
        uint32_t pair[2] = {(uint32_t)result, 0};
        memcpy((void *)d, pair, sizeof pair);
        return 0;
      }
      case XOS_STAT: case 107: case 195: case 196:
        stat_bytes = nr >= 195 ? 96 : 64;
        nr = XOS_STAT;
        break;
      case 108: case 197:
        if (linux_resolve(a) < 0) return -9;
        if (!valid(b, nr == 197 ? 96 : 64)) return -14;
        return linux_stat(NULL, a, (void *)b, nr == 197);
      case XOS_GETDENTS: case 220:
        if (linux_resolve(a) < 0) return -9;
        if (!valid(b, c)) return -14;
        return linux_dents(a, (void *)b, c, nr == 220);
#ifdef XOS_NO_EXECVE
      case XOS_READ: case XOS_WRITE: {
        int raw = linux_resolve(a);
        if (raw < 0) return raw;
        a = (unsigned)raw;
        break;
      }
#endif
      default: break;
    }
  }
  switch (nr) {
    case XOS_IOCTL: {
      int raw = linux_mode ? linux_resolve(a) : (int)a;
      if (raw < 0 || (raw < 3 && closed[raw])) return -9;
      if (linux_mode && linux_pipe_end(raw)) {
        if (b != 0x541b) return -25; // FIONREAD
        if (!valid(c, sizeof(int))) return -14;
        int available = linux_pipe_bytes();
        memcpy((void *)c, &available, sizeof available);
        return 0;
      }
      if (raw < 3) return -25;
      struct file *file = fs_file(raw);
      if (!file) return -9;
      if (file->ops != &dev_ops || dev_identity(NULL, file) != DEV_FB) return -25;
      unsigned size = fb_query_size(b);
      if (!size) return -25;
      if (!valid(c, size)) return -14;
      return fb_query(b, (void *)c);
    }
    case XOS_BRK:
      if (a >= heap_base && a <= APP_LIMIT &&
          (!linux_mode || a <= heap_end || linux_can_grow(heap_end, a))) {
        if (a > heap_end) memset((void *)heap_end, 0, a - heap_end);
        heap_end = a;
      }
      return (int)heap_end;
    case XOS_LSEEK:
      if (a < 3) return closed[a] ? -9 : -29;
      return fs_lseek(a, (int)b, c);
    case XOS_GETDENTS:
      if (c < sizeof(struct xos_dirent)) return -22;
      if (!valid(b, sizeof(struct xos_dirent))) return -14;
      return fs_getdents(a, (struct xos_dirent *)b);
    case XOS_UNLINK:
    case XOS_MKDIR:
    case XOS_RMDIR:
    case XOS_STAT:
    case XOS_OPEN:
      return file_call(nr, LINUX_AT_FDCWD, a, b, c, stat_bytes);
    case XOS_CLOSE:
      if (a >= 3) return fs_close(a);
      if (closed[a]) return -9;
      closed[a] = 1;
      return 0;
    case XOS_WRITE:
    case XOS_READ:
      return transfer(nr, a, b, c);
    default: return -38;
  }
}
