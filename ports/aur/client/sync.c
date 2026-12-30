// SPDX-License-Identifier: GPL-3.0-only
// Bounded static C builds. Run only the staged compiler and pacman, never shell text.
#include <ctype.h>
#include <errno.h>
#include <sys/stat.h>
#include "repo.h"
#include "syscall.h"

#define CC "/ram/xtcc"
#define PM "/ram/bin/pacman"
#define JOB "/ram/.xaur-build"
enum { MAX_ARGS = 16, MAX_UNITS = MAX_ARGS - 2, PLAN_BYTES = 2048 };
static char objects[MAX_UNITS][MAX_PATH], units[MAX_UNITS][MAX_PATH];
static char includes[MAX_ARGS][MAX_PATH], defines[MAX_ARGS][MAX_PATH];
static unsigned owner[MAX_ARGS];
static unsigned nobjects, ninclude, ndefine, nunits;
static char plan[PLAN_BYTES + 1];

static int run(const char **args) {
  const char *env[] = {"PATH=/ram/bin", "HOME=/ram", NULL};
  int pid = xos_call(NULL, 2, 0, 0, 0);
  if (pid < 0) {
    printf("Cannot fork: %d\n", pid);
    return 1;
  }
  if (!pid) {
    int rc = xos_call(NULL, 11, (uintptr_t)args[0], (uintptr_t)args, (uintptr_t)env);
    printf("Cannot exec %s: %d\n", args[0], rc);
    xos_call(NULL, 1, 127, 0, 0);
    __builtin_unreachable();
  }
  int status;
  int waited = xos_call(NULL, 7, pid, (uintptr_t)&status, 0);
  if (waited != pid || status) {
    printf("Command failed: %s\n", args[0]);
    return 1;
  }
  return 0;
}

static int absent(const char *path) {
  struct stat st;
  return stat(path, &st) && errno == ENOENT;
}

static int relative(const char *s) {
  if (!*s || *s == '/' || strlen(s) > 80) return 0;
  while (*s) {
    const char *start = s;
    while (*s && *s != '/') {
      if (!isalnum(*s) && !strchr("._+-", *s)) return 0;
      ++s;
    }
    unsigned len = s - start;
    if (!len || len > 63 || (start[0] == '.' && (len == 1 || (len == 2 && start[1] == '.'))))
      return 0;
    if (*s && !*++s) return 0;
  }
  return 1;
}

static int unit(const char *base, const char *name) {
  if (!relative(name) || nunits == MAX_UNITS) return 0;
  unsigned n = strlen(name);
  if (n < 3 || strcmp(name + n - 2, ".c")) return 0;
  snprintf(units[nunits], MAX_PATH, OUT "/%s/%s", base, name);
  return !access(units[nunits++], R_OK);
}

static int include(const char *base, const char *dir) {
  if (ninclude == MAX_ARGS) return 0;
  char *path = includes[ninclude];
  if (dir) {
    if (!relative(dir)) return 0;
    snprintf(path, MAX_PATH, "-I" OUT "/%s/%s", base, dir);
  } else snprintf(path, MAX_PATH, "-I" OUT "/%s", base);
  struct stat st;
  if (stat(path + 2, &st) || !S_ISDIR(st.st_mode)) return 0;
  for (unsigned i = 0; i < ninclude; ++i) if (!strcmp(includes[i], path)) return 1;
  ++ninclude;
  return 1;
}

static int define(const char *value) {
  if (ndefine == MAX_ARGS || strlen(value) > 80 || !(isalpha(*value) || *value == '_') ||
      !strncmp(value, "XOS_", 4) || !strncmp(value, "XLC_", 4)) return 0;
  const char *p = value;
  while (isalnum(*p) || *p == '_') ++p;
  if (p - value > 63) return 0;
  if (*p) {
    if (*p++ != '=' || !*p) return 0;
    for (; *p; ++p) if (!isalnum(*p) && !strchr("._+-", *p)) return 0;
  }
  snprintf(defines[ndefine++], MAX_PATH, "-D%s", value);
  return 1;
}

static int linked(const char **names, unsigned mask, const char *lib) {
  if (!strcmp(lib, "c")) return 1;
  for (unsigned i = 0; i < MAX_PACKAGES; ++i)
    if ((mask & (1u << i)) && (!strcmp(names[i], lib) || (!strncmp(names[i], "lib", 3) && !strcmp(names[i]+3, lib))))
      return 1;
  return 0;
}

static int read_plan(const char **names, unsigned index, unsigned mask) {
  const char *base = names[index];
  char path[MAX_PATH];
  nunits = ndefine = 0;
  if (!include(base, NULL)) return 0;
  snprintf(path, sizeof path, OUT "/%s/.xaur-plan", base);
  if (absent(path)) {
    snprintf(path, sizeof path, "%s.c", base);
    return unit(base, path);
  }
  int n = load_file(path, plan, PLAN_BYTES);
  if (n < 5 || memcmp(plan, "XAU1\n", 5) || plan[n-1] != '\n') return 0;
  plan[n] = 0;
  if (strlen(plan) != (unsigned)n) return 0;
  for (char *line = plan + 5; *line;) {
    char *end = strchr(line, '\n');
    if (!end || end - line < 3 || line[1] != ' ') return 0;
    *end = 0;
    const char *arg = line + 2;
    int ok = *line == 'I' ? include(base, arg) :
             *line == 'D' ? define(arg) :
             *line == 'L' ? linked(names, mask, arg) :
             *line == 'C' && unit(base, arg);
    if (!ok) return 0;
    line = end + 1;
  }
  return 1;
}

// Compile each dependency independently. Definitions must not leak across projects.
static int compile(const char **names, unsigned count, const struct dependencies *deps) {
  const char *args[MAX_ARGS + 1];
  for (unsigned index = 0; index < count; ++index) {
    unsigned prior = ninclude;
    if (!read_plan(names, index, deps[index].direct) || (index + 1 == count && !nunits) ||
        nobjects + nunits > MAX_UNITS) {
      printf("Unsupported build plan: %s\n", names[index]);
      return 1;
    }
    unsigned visible = ninclude - prior;
    for (unsigned i = prior; i < ninclude; ++i) owner[i] = 1u << index;
    for (unsigned i = 0; i < prior; ++i)
      if (deps[index].closure & owner[i]) ++visible;
    if (ndefine + visible + 4 > MAX_ARGS) {
      printf("Too many compiler arguments: %s\n", names[index]);
      return 1;
    }
    for (unsigned u = 0; u < nunits; ++u) {
      int direct = count == 1 && nunits == 1;
      unsigned n = 0;
      args[n++] = CC;
      if (direct) args[n++] = PAYLOAD;
      else {
        snprintf(objects[nobjects], MAX_PATH, JOB "/%u.o", nobjects);
        args[n++] = "-c";
        args[n++] = objects[nobjects++];
      }
      for (unsigned i = prior; i < ninclude; ++i) args[n++] = includes[i];
      for (unsigned i = 0; i < prior; ++i)
        if (deps[index].closure & owner[i]) args[n++] = includes[i];
      for (unsigned i = 0; i < ndefine; ++i) args[n++] = defines[i];
      args[n++] = units[u];
      args[n] = NULL;
      if (run(args)) return 1;
      if (direct) return 0;
    }
  }
  args[0] = CC;
  args[1] = PAYLOAD;
  for (unsigned i = 0; i < nobjects; ++i) args[2+i] = objects[i];
  args[2+nobjects] = NULL;
  return run(args);
}

int xaur_sync(const char **names, unsigned count,
              const struct dependencies *deps, const char *info) {
  if (!absent(PAYLOAD) || !absent(INBOX) || mkdir(JOB, 0755)) {
    puts("Build workspace occupied");
    return 1;
  }
  int rc = extract(names, count);
  if (!rc) {
    rc = compile(names, count, deps);
    while (nobjects) {
      if (unlink(objects[--nobjects]) && errno != ENOENT) rc = 1;
    }
    if (discard_sources()) rc = 1;
  }
  if (rmdir(JOB)) rc = 1;
  if (!rc) rc = xaur_package(info);
  if (!absent(PAYLOAD) && unlink(PAYLOAD)) rc = 1;
  if (!rc) {
    const char *install[] = {PM, "-U", "--noconfirm", INBOX, NULL};
    const char *verify[] = {PM, "-Qkk", names[count-1], NULL};
    rc = run(install);
    if (!rc && run(verify)) {
      puts("Installed but verification failed");
      rc = 1;
    }
  }
  if (!absent(INBOX) && unlink(INBOX)) rc = 1;
  if (rc) puts("xaur transaction failed");
  return rc;
}
