// SPDX-License-Identifier: GPL-3.0-only
// Keep / as the historical FAT listing, with /ram, /dev and /sd mount names.
// The initial /sd keeps bare names (even "ram" and "dev") on the card.
#include "path.h"
#include "fs.h"
#include <string.h>

char shell_cwd[XOS_PATH_MAX] = "/sd";

unsigned path_size(const char *s) {
  unsigned n = 0;
  while (s[n]) ++n;
  return n + 1;
}

static int directory(const char *path) {
  if (!path[1]) return 0; // Mounts remain reachable without a card.
  struct xos_stat st;
  int rc = fs_stat(path, &st);
  if (rc) return rc;
  return st.type == XOS_DT_DIR ? 0 : -20;
}

// Walk components in order. In particular, "missing/../file" must fail.
// Keep the last slash for the backend's regular-file vs directory checks.
int path_resolve(const char *cwd, const char *name, char *out) {
  if (!*name) return -2;
  if (*name == '/') cwd = "/";
  unsigned n = path_size(cwd) - 1;
  memcpy(out, cwd, n + 1);
  while (*name) {
    while (*name == '/') ++name;
    if (!*name) break;
    const char *part = name;
    while (*name && *name != '/') {
      if (*name == '\\' || (unsigned char)*name < 32) return -22;
      ++name;
    }
    unsigned size = name - part;
    if (part[0] == '.' && size == 1) continue;
    if (part[0] == '.' && size == 2 && part[1] == '.') {
      while (n > 1 && out[n-1] != '/') --n;
      if (n > 1) --n;
      out[n] = 0;
      continue;
    }
    if (n > 1) ++n;
    if (n + size >= XOS_PATH_MAX) return -36;
    out[n-1] = '/';
    memcpy(out+n, part, size);
    n += size;
    out[n] = 0;
    if (*name) {
      while (*name == '/') ++name;
      if (!*name) {
        if (n + 1 >= XOS_PATH_MAX) return -36;
        out[n++] = '/';
        out[n] = 0;
        break;
      }
      // Explicit mount points need no prefix lookup. In particular, do not
      // initialize an SD card twice on every absolute open under /sd.
      if (n == 3 && out[1] == 's' && out[2] == 'd') continue;
      int rc = directory(out);
      if (rc) return rc;
    }
  }
  return 0;
}

int path_cd(char *cwd, const char *name) {
  char path[XOS_PATH_MAX];
  int rc = path_resolve(cwd, name, path);
  if (rc) return rc;
  unsigned n = path_size(path) - 1;
  if (n > 1 && path[n-1] == '/') path[--n] = 0;
  rc = directory(path);
  if (!rc) memcpy(cwd, path, n + 1);
  return rc;
}

int path_renameat(const char *src_base, const char *from, const char *dst_base, const char *to) {
  char src[XOS_PATH_MAX], dst[XOS_PATH_MAX];
  int rc = path_resolve(src_base, from, src);
  if (!rc) rc = path_resolve(dst_base, to, dst);
  return rc ? rc : fs_rename(src, dst);
}

int path_rename(const char *cwd, const char *from, const char *to) {
  return path_renameat(cwd, from, cwd, to);
}

static int is_cwd(const char *path, const char *cwd) {
  // The native ABI passes raw RAM paths, which can have repeated slashes.
  while (*cwd && *cwd == *path) {
    if (*cwd == '/') while (path[1] == '/') ++path;
    ++cwd;
    ++path;
  }
  while (*path == '/' && path[1] == '/') ++path;
  return !*cwd && (!*path || (*path == '/' && !path[1]));
}

// No detached directory handles in RAMFS. Keep every live cwd usable.
// Never turn a final dot component into a request to remove its parent.
int path_rmdir(const char *cwd, const char *name, const char *path, const char *suspended) {
  unsigned end = path_size(name) - 1;
  while (end && name[end-1] == '/') --end;
  unsigned start = end;
  while (start && name[start-1] != '/') --start;
  if (end > start && name[start] == '.') {
    if (end-start == 1) return -22;
    if (end-start == 2 && name[start+1] == '.') return -39;
  }
  if (is_cwd(path, cwd) || is_cwd(path, shell_cwd) ||
      (suspended && is_cwd(path, suspended))) return -16;
  return fs_remove(path, 1);
}
