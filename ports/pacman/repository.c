// SPDX-License-Identifier: GPL-3.0-only
// A trusted, flat RAMFS repository. Each invocation scans at most eight
// archives. There is no remote server, package script or external index.
#include <dirent.h>
#include <errno.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include "transaction.h"
#include "archive_port.h"
#include "handle.h"
#include "trans.h"
#include "dbops.h"
#include "package.h"
#include "pkghash.h"

static int ends_with(const char *name, const char *ext) {
  size_t n = strlen(name), k = strlen(ext);
  return n >= k && !strcmp(name + n - k, ext);
}

static int offline_error(void) {
  fprintf(stderr, "error: cannot read offline repository\n");
  return -1;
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
  return offline_error();
}

// Validate the complete format before opening a print transaction.
int pm_valid_print_format(const char *format) {
  if (!pm_valid_text(format)) return 0;
  for (const char *p = format; *p; ++p) {
    if (*p != '%') continue;
    ++p;
    if (!*p || !strchr("nvrls%", *p)) return 0;
  }
  return 1;
}

// Stream exactly one pass. Expanded paths can contain percent signs;
// never feed them back through the format parser or use them as formats.
void pm_print_package(pmpkg_t *pkg, const char *format, enum pm_plan_source source) {
  int removing = source == PM_PLAN_REMOVE;
  for (const char *p = format; *p; ++p) {
    if (*p != '%') {
      putchar(*p);
      continue;
    }
    ++p;
    if (*p == 'n') fputs(alpm_pkg_get_name(pkg), stdout);
    else if (*p == 'v') fputs(alpm_pkg_get_version(pkg), stdout);
    else if (*p == 'r') fputs(source == PM_PLAN_SYNC ? "offline" : "local", stdout);
    else if (*p == 'l' && removing) printf("%s-%s", pkg->name, pkg->version);
    else if (*p == 'l') fputs(pkg->filename, stdout);
    else if (*p == 's') printf("%u", (unsigned)(removing ? pkg->isize : pkg->size));
    else putchar('%');
  }
  putchar('\n');
}

// Build a real libalpm cache without registering a downloader. The scan
// supplies sorted, unique packages. The hash takes its own list nodes.
static int populate_offline(pmdb_t *db) {
  alpm_list_t *packages;
  if (pm_repo_scan(&packages)) {
    if (!pm_errno) pm_errno = PM_ERR_DB_OPEN;
    return -1;
  }
  // Leave room below the upstream 70% resize threshold, even at the limit.
  pmpkghash_t *cache = _alpm_pkghash_create(2 * PM_REPO_LIMIT);
  if (!cache) goto invalid;
  unsigned count = 0;
  for (alpm_list_t *p = packages; p; p = p->next) {
    cache = _alpm_pkghash_add(cache, p->data);
    // 3.5.4 returns the original table if a node allocation fails.
    if (cache->entries != ++count) goto invalid;
  }
  alpm_list_free(packages);
  db->pkgcache = cache;
  return 0;
invalid:
  _alpm_pkghash_free(cache);
  alpm_list_free_inner(packages, (alpm_list_fn_free)_alpm_pkg_free);
  alpm_list_free(packages);
  pm_errno = PM_ERR_MEMORY;
  return offline_error();
}

static int open_view(pmtrans_t *trans, alpm_list_t **dbs) {
  static struct db_operations ops = {
    .populate = populate_offline, .unregister = _alpm_db_unregister
  };
  if (dbs) *dbs = NULL;
  if (!dbs || !handle || handle->trans != trans) {
    pm_errno = !dbs ? PM_ERR_WRONG_ARGS : !handle ? PM_ERR_HANDLE_NULL : PM_ERR_TRANS_NOT_NULL;
    return offline_error();
  }
  pm_errno = 0;
  if (!handle->dbs_sync) {
    pmdb_t *db = _alpm_db_new("offline", 0);
    if (!db) return offline_error();
    db->ops = &ops;
    alpm_list_t *list = alpm_list_add(NULL, db);
    if (!list) {
      _alpm_db_free(db);
      pm_errno = PM_ERR_MEMORY;
      return offline_error();
    }
    if (_alpm_db_load_pkgcache(db)) {
      alpm_list_free(list);
      _alpm_db_free(db);
      return -1;
    }
    // Only publish a complete database. The normal unregister path now
    // owns the database, its cache and the packages, including on errors.
    handle->dbs_sync = list;
  }
  *dbs = handle->dbs_sync;
  return 0;
}

int pm_repo_open_view(alpm_list_t **dbs) {
  return open_view(NULL, dbs);
}

// Both upgrade paths borrow cached candidates. Fresh -S groups and
// local -U instead give libalpm ownership of their file packages.
static pmtrans_t *upgrading;

int pm_repo_upgrading(const pmtrans_t *trans) {
  return trans && trans == upgrading;
}

// Reuse the fully validated cache for new requirements during upgrades.
// This cannot register a different database or reopen an archive.
alpm_list_t *pm_upgrade_cache(void) {
  if (!handle || !pm_repo_upgrading(handle->trans) || !handle->dbs_sync) return NULL;
  return alpm_db_get_pkgcache(handle->dbs_sync->data);
}

void pm_repo_release_targets(pmtrans_t *trans) {
  if (pm_repo_upgrading(trans)) upgrading = NULL;
  else alpm_list_free_inner(trans->add, (alpm_list_fn_free)_alpm_pkg_free);
}

static int borrow_upgrade_cache(pmtrans_t *trans, alpm_list_t **dbs) {
  if (!trans || trans->state != STATE_INITIALIZED || trans->add || trans->remove ||
      upgrading || open_view(trans, dbs)) return -1;
  upgrading = trans;
  return 0;
}

int pm_repo_begin_upgrade(pmtrans_t *trans, alpm_list_t **dbs) {
  if (borrow_upgrade_cache(trans, dbs)) return -1;
  // -Su validates local metadata even if the scan finds no candidates.
  // Named replacements validate during prepare, with the usual error report.
  pmdb_t *db = alpm_option_get_localdb();
  alpm_list_t *local = alpm_db_get_pkgcache(db);
  if (pm_errno) return -1;
  for (; local; local = local->next) {
    struct pm_deps deps;
    if (pm_db_read_deps(db, local->data, &deps)) return -1;
  }
  return 0;
}

static char fold(char c) {
  return c >= 'A' && c <= 'Z' ? c + ('a' - 'A') : c;
}

// No locale or regex engine in the guest. Search each field separately
// so that the end of a name cannot match the start of its description.
static int contains(const char *text, const char *term) {
  for (; *text; ++text) {
    unsigned i = 0;
    while (term[i] && fold(text[i]) == fold(term[i])) ++i;
    if (!term[i]) return 1;
  }
  return 0;
}

int pm_search_terms(alpm_list_t *terms) {
  for (alpm_list_t *t = terms; t; t = t->next) {
    if (!pm_valid_text(t->data)) {
      fprintf(stderr, "error: invalid search term\n");
      return -1;
    }
  }
  return 0;
}

int pm_search_match(alpm_list_t *terms, const char *name, const char *description) {
  for (alpm_list_t *t = terms; t; t = t->next)
    if (!contains(name, t->data) && !contains(description, t->data)) return 0;
  return 1;
}

int pm_repo_search(alpm_list_t *terms, alpm_list_t **packages) {
  *packages = NULL;
  alpm_list_t *list;
  if (pm_search_terms(terms) || pm_repo_scan(&list)) return -1;
  // Filter only after validating the entire repo. The archive loader
  // retains the packages, so unlink and free only the discarded nodes.
  for (alpm_list_t *p = list, *next; p; p = next) {
    next = p->next;
    const struct pm_archive *a = pm_loaded_archive(p->data);
    if (!a) {
      fprintf(stderr, "error: cannot read offline repository\n");
      return -1;
    }
    if (!pm_search_match(terms, a->name, a->description)) {
      list = alpm_list_remove_item(list, p);
      free(p);
    }
  }
  *packages = list;
  return 0;
}

struct plan {
  alpm_list_t *repo, *local;
  pmpkg_t *seen[PM_REPO_LIMIT];
  unsigned count;
  unsigned done[PM_REPO_LIMIT];
  pmpkg_t *ordered[PM_REPO_LIMIT];
  unsigned finished;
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
  const struct pm_archive *a = pm_loaded_archive(pkg);
  if (index >= PM_REPO_LIMIT || !a) goto invalid;
  const struct pm_deps *deps = &a->deps;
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
  plan->ordered[plan->finished++] = pkg;
  plan->done[index] = 1;
  return 0;
invalid:
  fprintf(stderr, "error: cannot resolve %s\n", pkg->name);
  return -1;
}

// Each DFS slot is initialized on first use. Clearing the complete plan
// here would make Clang emit REP STOS, unavailable on the compact core.
static int start_plan(struct plan *plan) {
  plan->count = 0;
  plan->finished = 0;
  pm_errno = 0;
  plan->local = alpm_db_get_pkgcache(alpm_option_get_localdb());
  if (!pm_errno) return 0;
  fprintf(stderr, "error: cannot read local database\n");
  return -1;
}

// -U has already loaded each archive and libalpm owns the unique targets.
// Resolve only against the installed cache and this explicit list. Do not
// reorder in place until every target has been checked, even on a cycle.
int pm_order_archives(alpm_list_t *packages) {
  struct plan plan;
  unsigned count = alpm_list_count(packages);
  if (count < 2 || count > PM_REPO_LIMIT || start_plan(&plan)) return -1;
  plan.repo = packages;
  for (alpm_list_t *it = packages; it; it = it->next) {
    pmpkg_t *pkg = it->data;
    if (_alpm_pkg_find(plan.local, pkg->name)) {
      fprintf(stderr, "error: version change requires a single target: %s\n", pkg->name);
      return -1;
    }
    if (resolve(&plan, pkg)) return -1;
  }
  if (plan.finished != count) return -1;
  for (unsigned i = 0; i < count; ++i, packages = packages->next)
    packages->data = plan.ordered[i];
  return 0;
}

// All explicit targets share a scan and a dependency graph. Only writes
// hold the sync lock. A repeated command-line name is a usage error.
// Dependencies that are also explicit targets are resolved only once.
int pm_repo_add(alpm_list_t *targets, int needed) {
  if (!targets || alpm_list_count(targets) > PM_REPO_LIMIT) {
    fprintf(stderr, "error: expected 1 to %u offline targets\n", (unsigned)PM_REPO_LIMIT);
    return -1;
  }
  struct plan plan;
  if (start_plan(&plan)) return -1;
  if (!targets->next && _alpm_pkg_find(plan.local, targets->data)) {
    // Seed the same graph as -Su with just this replacement. The common
    // prepare step may add fresh providers but cannot update other names.
    alpm_list_t *dbs;
    if (borrow_upgrade_cache(handle->trans, &dbs)) return -1;
    plan.repo = alpm_db_get_pkgcache(dbs->data);
    if (pm_errno) return -1;
  } else if (pm_repo_scan(&plan.repo)) return -1;
  pmpkg_t *installed[PM_REPO_LIMIT];
  unsigned count = 0;
  for (alpm_list_t *p = targets; p; p = p->next) {
    const char *name = p->data;
    for (alpm_list_t *q = targets; q != p; q = q->next) {
      if (!strcmp(name, q->data)) {
        fprintf(stderr, "error: duplicate target: %s\n", name);
        return -1;
      }
    }
    pmpkg_t *target = _alpm_pkg_find(plan.repo, name);
    if (!target) {
      fprintf(stderr, "error: target not found: %s\n", name);
      return -1;
    }
    pmpkg_t *local = _alpm_pkg_find(plan.local, name);
    if (!local) {
      if (resolve(&plan, target)) return -1;
      continue;
    }

    // Only single-target sync can replace an installed package. In
    // a group, --needed may skip an equal version but never replace one.
    if (targets->next) {
      if (!needed) {
        fprintf(stderr, "error: already installed: %s (use --needed to skip equal versions)\n", name);
        return -1;
      }
      pm_errno = 0;
      int cmp = _alpm_pkg_compare_versions(target, local);
      if (pm_errno) {
        fprintf(stderr, "error: cannot compare offline versions\n");
        return -1;
      }
      if (cmp) {
        fprintf(stderr, "error: version change requires a single target: %s\n", name);
        return -1;
      }
    }
    installed[count++] = target;
  }

  // Unlike -U, sync has not submitted any archive to libalpm yet.
  for (unsigned i = 0; i < plan.finished; ++i) {
    pmpkg_t *pkg = plan.ordered[i];
    if (alpm_add_pkg(pkg)) {
      fprintf(stderr, "error: cannot resolve %s\n", pkg->name);
      return -1;
    }
    // alpm_add_pkg defaults to explicit. A provider may have been
    // resolved before its own name appeared on the command line.
    if (!alpm_list_find_str(targets, pkg->name)) pkg->reason = PM_PKG_REASON_DEPEND;
  }

  // Defer the upstream --needed notices until all names and dependencies
  // resolve. alpm_add_pkg still enforces strictly newer replacements.
  for (unsigned i = 0; i < count; ++i) {
    pmpkg_t *target = installed[i];
    if (!alpm_add_pkg(target)) continue;
    if (pm_errno == PM_ERR_TRANS_DUP_TARGET)
      fprintf(stderr, "error: already installed: %s\n", target->name);
    else
      fprintf(stderr, "error: cannot upgrade %s (%s)\n", target->name, alpm_strerrorlast());
    return -1;
  }
  return 0;
}
