// SPDX-License-Identifier: GPL-3.0-only
// Read-only adapters for the 3.5.4 local database. No implicit PATH lookup.
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include "local_query.h"
#include "transaction.h"
#include "dbops.h"

// The Linux host also exercises this code. Check every directory before
// lstat of the leaf so a link cannot redirect a query outside its root.
static const char *relative_file(const char *target) {
  const char *root = alpm_option_get_root();
  size_t n = strlen(root);
  char path[PATH_MAX];
  struct stat st;
  if (!n || root[n-1] != '/' || strncmp(target, root, n) || strlen(target) >= sizeof path ||
      !pm_canonical(target+1) || strchr(target, '\\')) return NULL;
  strcpy(path, target);
  for (char *p = path+1; (p = strchr(p, '/')); ++p) {
    *p = 0;
    if (lstat(path, &st) || !S_ISDIR(st.st_mode)) return NULL;
    *p = '/';
  }
  if (lstat(target, &st) || !S_ISREG(st.st_mode) || st.st_nlink != 1) return NULL;
  return target+n;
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
  // Each invocation handles one read-only command and exits. Never return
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
