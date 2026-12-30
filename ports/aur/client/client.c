// SPDX-License-Identifier: GPL-3.0-only
// Native AUR source cache and installer. Parse one package per .SRCINFO, never PKGBUILD.
#include <ctype.h>
#include <dirent.h>
#include <errno.h>
#include <sys/stat.h>
#include "repo.h"

enum { EDGES = 12 };
struct package {
  char name[MAX_NAME + 1], version[24], desc[128], deps[EDGES][49];
  unsigned edges, done;
};
static struct package graph[MAX_PACKAGES];
static const char *order[MAX_PACKAGES];
static struct dependencies deps[MAX_PACKAGES];
static unsigned nodes, count;
static char metadata[8193];
static int syncing;
static char licenses[8][97];
static unsigned nlicenses;

#ifdef XAUR_NETWORK
extern int xaur_cache_valid(const char *name);
extern int xaur_fetch(const char *name);
static int ensure_cached(const char *name) {
  char path[MAX_PATH];
  struct stat st;
  snprintf(path, sizeof path, REPO "/%s", name);
  if (!stat(path, &st)) return S_ISDIR(st.st_mode) && xaur_cache_valid(name);
  return errno == ENOENT && !xaur_fetch(name);
}
#endif

static int remember_license(const char *value) {
  for (unsigned i = 0; i < nlicenses; ++i)
    if (!strcmp(licenses[i], value)) return 1;
  if (nlicenses == 8 || strlen(value) > 96) return 0;
  strcpy(licenses[nlicenses++], value);
  return 1;
}

static int token(const char *s, int package) {
  if (!isalnum(*s) || strlen(s) > MAX_NAME) return 0;
  for (; *s; ++s) {
    if (package && *s >= 'A' && *s <= 'Z') return 0;
    if (!isalnum(*s) && !strchr(package ? "_.+-" : "_.+", *s)) return 0;
  }
  return 1;
}

static char *trim(char *s) {
  while (isspace(*s)) ++s;
  char *end = s + strlen(s);
  while (end != s && isspace(end[-1])) --end;
  *end = 0;
  return s;
}

static int parse(struct package *pkg, const char *name) {
  char path[MAX_PATH];
  snprintf(path, sizeof path, REPO "/%s/.SRCINFO", name);
  int n = load_file(path, metadata, sizeof metadata - 1);
  if (n < 0) return 0;
  for (int i = 0; i < n; ++i) {
    char c = metadata[i];
    if ((c < 32 && c != '\t' && c != '\r' && c != '\n') || c > 126) return 0;
  }
  metadata[n] = 0;
  int licensed = 0;
  char *base = NULL, *key = NULL, *ver = NULL, *rel = NULL, *desc = NULL, *next;
  memset(pkg, 0, sizeof *pkg);
  for (char *line = metadata; line; line = next) {
    next = strchr(line, '\n');
    if (next) *next++ = 0;
    line = trim(line);
    if (!*line || *line == '#') continue;
    char *value = strchr(line, '=');
    if (!value) return 0;
    *value++ = 0;
    value = trim(value);
    if (!*value) return 0;
    char *field = trim(line), **slot = NULL;
    if (!strcmp(field, "pkgbase")) slot = &base;
    else if (!strcmp(field, "pkgname")) slot = &key;
    else if (!strcmp(field, "pkgver")) slot = &ver;
    else if (!strcmp(field, "pkgrel")) slot = &rel;
    else if (!strcmp(field, "pkgdesc")) slot = &desc;
    else if (!strcmp(field, "license")) {
      if (syncing && !remember_license(value)) return 0;
      licensed = 1;
    } else if (!strcmp(field, "depends")) {
      if (!strcmp(value, "glibc") || !strcmp(value, "gcc-libs")) continue;
      if (pkg->edges == EDGES || strlen(value) >= sizeof pkg->deps[0]) return 0;
      strcpy(pkg->deps[pkg->edges++], value);
    } else if (!strcmp(field, "makedepends")) {
      if (strcmp(value, "make") && strcmp(value, "cmake") && strcmp(value, "gcc") &&
          strcmp(value, "automake") && strcmp(value, "autoconf")) return 0;
    } else if (strcmp(field, "arch") && strcmp(field, "url") && strcmp(field, "source") &&
               strcmp(field, "sha256sums") &&
               strcmp(field, "sha384sums") && strcmp(field, "sha512sums") &&
               strcmp(field, "md5sums") && strcmp(field, "sha1sums")) return 0;
    if (slot) {
      if (*slot) return 0;
      *slot = value;
    }
  }
  if ((syncing && !licensed) || !base || !key || strcmp(name, base) || strcmp(name, key) || !ver || !token(ver, 0) ||
      !rel || !desc || strlen(desc) >= sizeof pkg->desc) return 0;
  for (const char *p = rel; *p; ++p) if (!isdigit(*p)) return 0;
  if (strlen(ver) + strlen(rel) + 1 >= sizeof pkg->version) return 0;
  snprintf(pkg->version, sizeof pkg->version, "%s-%s", ver, rel);
  strcpy(pkg->desc, desc);
  strcpy(pkg->name, name);
  return 1;
}

// Compare components without converting long digit sequences into machine ints.
static int numeric(const char *s) {
  int release = 0;
  if (!isdigit(*s)) return 0;
  for (; *s; ++s) {
    if (isdigit(*s)) continue;
    if (release || (*s != '.' && *s != '-') || !isdigit(s[1])) return 0;
    if (*s == '-') release = 1;
  }
  return 1;
}

static int compare(const char *a, const char *b) {
  for (;;) {
    while (*a == '0') ++a;
    while (*b == '0') ++b;
    unsigned na = 0, nb = 0;
    while (isdigit(a[na])) ++na;
    while (isdigit(b[nb])) ++nb;
    if (na != nb) return na < nb ? -1 : 1;
    int diff = memcmp(a, b, na);
    if (diff) return diff;
    a += na;
    b += nb;
    if (*a != *b) return *a == '.' ? 1 : -1;
    if (!*a) return 0;
    ++a;
    ++b;
  }
}

static int satisfies(const struct package *p, const char *spec) {
  if (!*spec) return 1;
  char op = *spec++, actual[24];
  int inclusive = op != '=' && *spec == '=';
  if (inclusive) ++spec;
  if (!*spec || strlen(spec) >= sizeof actual) return 0;
  strcpy(actual, p->version);
  if (!strchr(spec, '-')) *strchr(actual, '-') = 0;
  if (op == '=') return !strcmp(actual, spec);
  if (!numeric(spec) || !numeric(actual)) return 0;
  int diff = compare(actual, spec);
  return !diff ? inclusive : op == '>' ? diff > 0 : diff < 0;
}

static int visit(const char *name, const char *constraint, unsigned depth) {
  struct package *p = graph;
  while (p < graph + nodes && strcmp(p->name, name)) ++p;
  if (p == graph + nodes) {
    if (nodes == MAX_PACKAGES || depth >= MAX_DEPTH) {
      puts("Dependency limit exceeded");
      return 0;
    }
#ifdef XAUR_NETWORK
    if (syncing && !ensure_cached(name)) return 0;
#endif
    if (!parse(p, name)) {
      printf("Missing or invalid metadata: %s\n", name);
      return 0;
    }
    ++nodes;
    struct dependencies mask = {0};
    for (unsigned i = 0; i < p->edges; ++i) {
      const char *dep = p->deps[i];
      unsigned n = 0;
      while (dep[n] && !strchr("=<>", dep[n])) ++n;
      char key[MAX_NAME + 1];
      if (!n || n > MAX_NAME) goto bad;
      memcpy(key, dep, n);
      key[n] = 0;
      if (!token(key, 1)) goto bad;
      if (!visit(key, dep + n, depth + 1)) return 0;
      for (unsigned j = 0; j < count; ++j) {
        if (strcmp(order[j], key)) continue;
        mask.direct |= 1u << j;
        mask.closure |= (1u << j) | deps[j].closure;
        break;
      }
      continue;
bad:
      printf("Invalid dependency: %s\n", dep);
      return 0;
    }
    p->done = 1;
    deps[count] = mask;
    order[count++] = p->name;
  } else if (!p->done) {
    printf("Dependency cycle: %s\n", name);
    return 0;
  }
  if (!satisfies(p, constraint)) {
    printf("Unsatisfied: %s%s (have %s)\n", name, constraint, p->version);
    return 0;
  }
  return 1;
}

static int list(void) {
  DIR *d = opendir(REPO);
  if (!d) return 1;
  struct dirent *e;
  int ok = 1;
  for (;;) {
    errno = 0;
    e = readdir(d);
    if (!e) {
      ok = !errno;
      break;
    }
    if (e->d_type != DT_DIR || !token(e->d_name, 1)) continue;
    if (nodes == MAX_PACKAGES || !parse(&graph[nodes], e->d_name)) {
      ok = 0;
      break;
    }
    ++nodes;
  }
  if (closedir(d) || !ok) return 1;
  // Stable lexical order independent of RAMFS node allocation.
  for (unsigned i = 0; i < nodes; ++i) {
    unsigned j = i;
    while (j && strcmp(graph[i].name, order[j-1]) < 0) {
      order[j] = order[j-1];
      --j;
    }
    order[j] = graph[i].name;
  }
  for (unsigned i = 0; i < nodes; ++i) puts(order[i]);
  return 0;
}

static int install(const char *base) {
  char path[MAX_PATH];
  snprintf(path, sizeof path, "/ram/bin/%s", base);
  if (!strcmp(base, "pacman") || !strcmp(base, "xaur") || !access(path, F_OK) ||
      errno != ENOENT) {
    puts("Installation target unavailable");
    return 1;
  }
  if (access("/ram/xtcc", X_OK) || access("/ram/bin/pacman", X_OK)) {
    puts("Stage TinyCC and pacman first");
    return 1;
  }
  syncing = 1;
  if (!visit(base, "", 0)) return 1;
  // The graph starts with the root. Only the root executable is installed.
  // Include all source licenses, but do not invent shared library packages.
  char *release = strchr(graph->version, '-');
  *release++ = 0;
  int n = snprintf(metadata, sizeof metadata,
                   "pkgbase = %s\npkgname = %s\npkgver = %s\npkgrel = %s\npkgdesc = %s\n",
                   base, base, graph->version, release, graph->desc);
  for (unsigned i = 0; i < nlicenses; ++i)
    n += snprintf(metadata + n, sizeof metadata - n, "license = %s\n", licenses[i]);
  return xaur_sync(order, count, deps, metadata);
}

int main(int argc, char **argv) {
  if (argc == 2 && !strcmp(argv[1], "list")) {
    if (!list()) return 0;
    puts("Repository unavailable, invalid or too large");
    return 1;
  }
  if (argc == 3 && token(argv[2], 1)) {
    if (!strcmp(argv[1], "-S")) return install(argv[2]);
    if (!strcmp(argv[1], "info")) {
      if (!parse(graph, argv[2])) {
        printf("Missing or invalid metadata: %s\n", argv[2]);
        return 1;
      }
      printf("%s %s\n%s\n", graph->name, graph->version, graph->desc);
      for (unsigned i = 0; i < graph->edges; ++i) printf("depends %s\n", graph->deps[i]);
      return 0;
    }
    if (!strcmp(argv[1], "resolve") || !strcmp(argv[1], "extract")) {
      if (!visit(argv[2], "", 0)) return 1;
      if (!strcmp(argv[1], "extract")) return extract(order, count);
      for (unsigned i = 0; i < count; ++i) puts(order[i]);
      return 0;
    }
  }
  puts("Usage: xaur list | info BASE | resolve BASE | extract BASE | -S BASE");
  return 2;
}
