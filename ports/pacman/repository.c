// SPDX-License-Identifier: GPL-3.0-only
// A trusted, flat RAMFS repository. Each invocation scans at most eight
// archives. There is no remote server, package script or external index.
#include <dirent.h>
#include <errno.h>
#include <stdio.h>
#include <string.h>
#include <sys/stat.h>
#include "transaction.h"
#include "archive_port.h"
#include "package.h"

static int ends_with(const char *name, const char *ext) {
  size_t n = strlen(name), k = strlen(ext);
  return n >= k && !strcmp(name + n - k, ext);
}

// Read every candidate before publishing the listing. Package identity
// comes from .PKGINFO. Duplicate versions are ambiguous even if file names
// differ. A failed directory read must not become a partial repository.
int pm_repo_scan(alpm_list_t **packages) {
  char path[PATH_MAX];
  struct stat st;
  pmdb_t *db = alpm_option_get_localdb();
  *packages = NULL;
  if (!pm_root_valid()) goto invalid;
  pm_errno = 0;
  alpm_db_get_pkgcache(db);
  if (pm_errno) goto invalid;
  int n = snprintf(path, sizeof path, "%srepo", alpm_option_get_root());
  if (n < 0 || (unsigned)n + 65 > sizeof path || lstat(path, &st) || !S_ISDIR(st.st_mode))
    goto invalid;
  DIR *dir = opendir(path);
  if (!dir) goto invalid;
  path[n++] = '/';
  alpm_list_t *list = NULL;
  unsigned count = 0;
  int ok = 0;
  for (;;) {
    errno = 0;
    struct dirent *entry = readdir(dir);
    if (!entry) {
      ok = !errno;
      break;
    }
    const char *file = entry->d_name;
    if (!ends_with(file, ".pkg.tar") && !ends_with(file, ".pkg.tar.gz")) continue;
    if (count == PM_REPO_LIMIT || strlen(file) > 63 || !pm_valid_name(file)) break;
    strcpy(path+n, file);
    pmpkg_t *pkg;
    if (lstat(path, &st) || !S_ISREG(st.st_mode) || st.st_nlink != 1 ||
        alpm_pkg_load(path, 1, &pkg) || _alpm_pkg_find(list, pkg->name)) break;
    list = alpm_list_add(list, pkg);
    if (!list || alpm_list_last(list)->data != pkg) break;
    ++count;
  }
  if (closedir(dir) || !ok) goto invalid;
  if (count > 1) list = alpm_list_msort(list, count, _alpm_pkg_cmp);
  *packages = list;
  return 0;
invalid:
  fprintf(stderr, "error: cannot read offline repository\n");
  return -1;
}

struct plan {
  alpm_list_t *repo, *local;
  pmpkg_t *seen[PM_REPO_LIMIT];
  unsigned count;
  unsigned done[PM_REPO_LIMIT];
};

// DFS depth is bounded by the number of archives. A second visit to a
// finished vertex shares the provider. A visit while active is a cycle.
static int resolve(struct plan *plan, pmpkg_t *pkg) {
  unsigned index = plan->count;
  for (unsigned i = 0; i < index; ++i) {
    if (plan->seen[i] != pkg) continue;
    if (plan->done[i]) return 0;
    fprintf(stderr, "error: dependency cycle through %s\n", pkg->name);
    return -1;
  }
  const struct pm_deps *deps = pm_loaded_deps(pkg);
  if (index >= PM_REPO_LIMIT || !deps) goto invalid;
  plan->seen[index] = pkg;
  plan->done[index] = 0;
  ++plan->count;
  for (unsigned i = 0; i < deps->count; ++i) {
    const char *spec = deps->items[i];
    pm_errno = 0;
    pmpkg_t *dep = alpm_find_satisfier(plan->local, spec);
    if (pm_errno) goto invalid;
    if (dep) continue;
    dep = alpm_find_satisfier(plan->repo, spec);
    if (pm_errno) goto invalid;
    // A group install never upgrades an existing provider implicitly.
    if (!dep || _alpm_pkg_find(plan->local, dep->name)) {
      fprintf(stderr, "error: %s requires %s\n", pkg->name, spec);
      return -1;
    }
    if (resolve(plan, dep)) return -1;
  }
  if (alpm_add_pkg(pkg)) goto invalid;
  plan->done[index] = 1;
  return 0;
invalid:
  fprintf(stderr, "error: cannot resolve %s\n", pkg->name);
  return -1;
}

int pm_repo_add(const char *name) {
  struct plan plan;
  if (pm_repo_scan(&plan.repo)) return -1;
  plan.count = 0;
  plan.local = alpm_db_get_pkgcache(alpm_option_get_localdb());
  if (pm_errno) {
    fprintf(stderr, "error: cannot read local database\n");
    return -1;
  }
  pmpkg_t *target = _alpm_pkg_find(plan.repo, name);
  if (!target) {
    fprintf(stderr, "error: target not found: %s\n", name);
    return -1;
  }
  if (_alpm_pkg_find(plan.local, name)) {
    fprintf(stderr, "error: already installed: %s\n", name);
    return -1;
  }
  return resolve(&plan, target);
}
