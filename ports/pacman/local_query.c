// SPDX-License-Identifier: GPL-3.0-only
// Read-only adapters for the 3.5.4 local database. No implicit PATH lookup.
#include <fcntl.h>
#include <unistd.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include "local_query.h"
#include "transaction.h"
#include "dbops.h"
#include "package.h"

// Walk the parents before inspecting a leaf. Neither query may follow a
// link in the private, single-writer trees used for Linux tests.
static const char *inspect_file(char *path, struct stat *st) {
  for (char *p = path+1; (p = strchr(p, '/')); ++p) {
    *p = 0;
    int rc = lstat(path, st);
    *p = '/';
    if (rc) return "missing or inaccessible";
    if (!S_ISDIR(st->st_mode)) return "unsafe file";
  }
  if (lstat(path, st)) return "missing or inaccessible";
  if (!S_ISREG(st->st_mode) || st->st_nlink != 1) return "unsafe file";
  return NULL;
}

static const char *relative_file(const char *target) {
  const char *root = alpm_option_get_root();
  size_t n = strlen(root);
  char path[PATH_MAX];
  struct stat st;
  if (!n || root[n-1] != '/' || strncmp(target, root, n) || strlen(target) >= sizeof path ||
      !pm_canonical(target+1) || strchr(target, '\\')) return NULL;
  strcpy(path, target);
  return inspect_file(path, &st) ? NULL : target+n;
}

// Stream a bounded payload without allocating another transaction image.
// Verify the opened file and EOF as well as the recorded byte count.
static const char *check_file(char *path, unsigned size, unsigned mode, unsigned expected) {
  struct stat st, opened;
  const char *problem = inspect_file(path, &st);
  if (problem) return problem;
  if ((st.st_mode & 07777) != mode) return "mode mismatch";
  if (st.st_size != size) return "size mismatch";
  int fd = open(path, O_RDONLY);
  if (fd < 0) return "missing or inaccessible";
  if (fstat(fd, &opened) || opened.st_dev != st.st_dev || opened.st_ino != st.st_ino ||
      opened.st_mode != st.st_mode || opened.st_size != st.st_size || opened.st_nlink != 1) {
    problem = "unsafe file";
  } else {
    unsigned char bytes[512];
    unsigned sum = PM_CHECKSUM_INIT;
    while (size) {
      int got = read(fd, bytes, size < sizeof bytes ? size : sizeof bytes);
      if (got <= 0) break;
      sum = pm_checksum_update(sum, bytes, got);
      size -= got;
    }
    if (size || read(fd, bytes, 1) != 0) problem = "read failed";
    else if (sum != expected) problem = "checksum mismatch";
  }
  return close(fd) ? "close failed" : problem;
}

int pm_query_check(pmpkg_t *pkg, int quiet) {
  struct pm_checks checks;
  const char *name = alpm_pkg_get_name(pkg);
  int rc = pm_db_read_checks(alpm_option_get_localdb(), pkg, &checks);
  if (rc) {
    fprintf(stderr, "error: %s: %s file fingerprints\n", name, rc > 0 ? "no" : "cannot read");
    return 1;
  }
  const char *root = alpm_option_get_root();
  unsigned changed = 0;
  for (unsigned i = 0; i < checks.count; ++i) {
    char path[PATH_MAX];
    int n = snprintf(path, sizeof path, "%s%s", root, checks.entries[i].file);
    if (n < 0 || (unsigned)n >= sizeof path) {
      fprintf(stderr, "error: %s: path too long\n", name);
      return 1;
    }
    const char *problem = check_file(path, checks.entries[i].size,
                                      checks.entries[i].mode, checks.entries[i].sum);
    if (!problem) continue;
    ++changed;
    if (quiet) printf("%s %s\n", name, path);
    else fprintf(stderr, "warning: %s: %s (%s)\n", name, path, problem);
  }
  if (!quiet) printf("%s: %u total file%s, %u altered file%s\n", name, checks.count,
                     checks.count == 1 ? "" : "s", changed, changed == 1 ? "" : "s");
  return changed != 0;
}

int pm_query_owner(const char *target, pmpkg_t **owner) {
  *owner = NULL;
  const char *path = relative_file(target);
  if (!path) {
    fprintf(stderr, "error: invalid ownership path: %s\n", target);
    return -1;
  }
  pm_errno = 0;
  pmdb_t *db = alpm_option_get_localdb();
  alpm_list_t *cache = alpm_db_get_pkgcache(db);
  if (pm_errno) goto invalid;
  // Keep checking after a match. A second owner or a damaged later
  // record makes the first answer unreliable.
  pmpkg_t *match = NULL;
  for (alpm_list_t *it = cache; it; it = it->next) {
    alpm_list_t *files;
    if (pm_db_read_files(db, it->data, &files)) goto invalid;
    for (; files; files = files->next) {
      if (!pm_canonical(files->data)) goto invalid;
      if (strcmp(path, files->data)) continue;
      if (match) goto invalid;
      match = it->data;
    }
  }
  *owner = match;
  return 0;
invalid:
  fprintf(stderr, "error: cannot read ownership records\n");
  return -1;
}

// Stage matches from the checked local records. Even quiet output must
// wait for the last record, because a damaged one may hide a match.
alpm_list_t *pm_query_search(pmdb_t *db, alpm_list_t *terms) {
  if (pm_search_terms(terms)) return NULL;
  alpm_list_t *matches = NULL;
  pm_errno = 0;
  alpm_list_t *cache = alpm_db_get_pkgcache(db);
  if (pm_errno) goto invalid;
  for (alpm_list_t *it = cache; it; it = it->next) {
    pmpkg_t *pkg = it->data;
    struct pm_deps deps;
    char desc[PM_DESCRIPTION_LEN];
    if (pm_db_read_metadata(db, pkg, &deps, desc)) goto invalid;
    if (!pm_search_match(terms, pkg->name, desc)) continue;
    // No upstream lazy INFRQ_DESC read. The cache releases the description
    // along with the package, including on a later allocation failure.
    if (*desc && !(pkg->desc = strdup(desc))) goto invalid;
    matches = alpm_list_add(matches, pkg);
    if (!matches || alpm_list_last(matches)->data != pkg) goto invalid;
  }
  return matches;
invalid:
  alpm_list_free(matches);
  fprintf(stderr, "error: cannot read local package database\n");
  return NULL;
}

// Build the reverse edges once, in the local cache's package-name order.
// A missing provider remains visible in Depends On but has no reverse edge.
struct record {
  pmpkg_t *pkg;
  struct pm_deps deps;
  alpm_list_t *required;
};

static struct record *lookup(struct record *records, pmpkg_t *pkg) {
  for (; records->pkg; ++records)
    if (records->pkg == pkg) return records;
  return NULL;
}

static struct record *load_graph(void) {
  pm_errno = 0;
  pmdb_t *db = alpm_option_get_localdb();
  alpm_list_t *cache = alpm_db_get_pkgcache(db);
  if (!cache || pm_errno) return NULL;
  struct record *records = calloc(alpm_list_count(cache)+1, sizeof *records);
  if (!records) return NULL;
  struct record *r = records;
  for (alpm_list_t *it = cache; it; it = it->next, ++r) {
    r->pkg = it->data;
    if (pm_db_read_deps(db, r->pkg, &r->deps)) return NULL;
  }
  for (r = records; r->pkg; ++r) {
    for (unsigned i = 0; i < r->deps.count; ++i) {
      pmpkg_t *provider = alpm_find_satisfier(cache, r->deps.items[i]);
      if (pm_errno) return NULL;
      if (!provider) continue;
      struct record *parent = lookup(records, provider);
      if (!parent) return NULL;
      const char *name = alpm_pkg_get_name(r->pkg);
      parent->required = alpm_list_add(parent->required, (void *)name);
      if (!parent->required || alpm_list_last(parent->required)->data != name) return NULL;
    }
  }
  return records;
}

int pm_query_info(pmpkg_t *pkg, const struct pm_deps **deps, alpm_list_t **required) {
  // Each invocation handles one command and exits. Never return
  // a partial graph after an unreadable record or allocation failure.
  static struct record *records;
  static int attempted;
  if (!attempted) {
    attempted = 1;
    records = load_graph();
    if (!records) fprintf(stderr, "error: cannot read installed dependencies\n");
  }
  if (!records) return -1;
  struct record *record = lookup(records, pkg);
  if (!record) return -1;
  *deps = &record->deps;
  *required = record->required;
  return 0;
}

// -Rs traverses the pre-commit snapshot. Match only version-compatible
// edges and keep the upstream distinction between a target and its users.
int pm_dep_edge(pmpkg_t *consumer, pmpkg_t *provider) {
  const struct pm_deps *deps;
  alpm_list_t *required;
  if (pm_query_info(provider, &deps, &required)) {
    pm_errno = PM_ERR_DB_OPEN;
    return 0;
  }
  return alpm_list_find_str(required, alpm_pkg_get_name(consumer)) != NULL;
}

// The offline directory contains at most one candidate per package name.
// Compare once per installed package, before printing even the first row.
// A memory error in vercmp must not silently turn an update into a nonmatch.
static struct {
  pmpkg_t *local, *candidate;
} updates[PM_REPO_LIMIT];
static unsigned update_count;

int pm_query_prepare(alpm_list_t *installed, int upgrades, int foreign, int need_graph) {
  if (need_graph && installed) {
    // Read every reason and dependency before even a named filter can
    // print its first result. The same snapshot provides reverse edges.
    const struct pm_deps *deps;
    alpm_list_t *required;
    if (pm_query_info(installed->data, &deps, &required)) return -1;
  }
  if (!upgrades && !foreign) return 0;
  alpm_list_t *offline;
  if (pm_repo_open_view(&offline)) return -1;
  if (!upgrades) return 0;
  for (alpm_list_t *p = installed; p; p = p->next) {
    pm_errno = 0;
    pmpkg_t *candidate = alpm_sync_newversion(p->data, offline);
    if (pm_errno || (candidate && update_count == PM_REPO_LIMIT)) {
      fprintf(stderr, "error: cannot compare offline versions\n");
      return -1;
    }
    if (!candidate) continue;
    updates[update_count].local = p->data;
    updates[update_count].candidate = candidate;
    ++update_count;
  }
  return 0;
}

pmpkg_t *pm_query_update(pmpkg_t *installed) {
  for (unsigned i = 0; i < update_count; ++i)
    if (updates[i].local == installed) return updates[i].candidate;
  return NULL;
}
