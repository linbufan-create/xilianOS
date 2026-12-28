// SPDX-License-Identifier: GPL-3.0-only
// Local libalpm adapter for install, removal and bounded offline upgrades.
// No external helper, package script, recursive delete or unchecked overwrite.
#include <errno.h>
#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>
#include "transaction.h"
#include "local_query.h"
#include "deps.h"
#include "archive_port.h"
#include "dbops.h"
#include "package.h"
#include "trans.h"
#include "util.h"

// Keep the complete previous version in BSS until the new records and
// files have both been read back. Each guest runs one transaction.
struct file_set {
  pmpkg_t *pkg;
  struct pm_archive payload;
  char targets[PM_MAX_FILES][PATH_MAX];
};
// One incoming set and one rollback snapshot per package at peak.
// Leave room in the i386 app arena for the image, archive buffers and DB.
_Static_assert(2 * PM_REPO_LIMIT * sizeof(struct file_set) <= 2 * 1024 * 1024,
               "transaction payloads exceed the 2 MiB budget");
static struct file_set previous;
// These buffers live for one guest invocation. The loader retains archive
// bytes so a transaction never reopens its inputs after dependency checks.
static struct file_set *loaded[PM_REPO_LIMIT], *batch[PM_REPO_LIMIT];
static unsigned loaded_count, batch_count;

static struct file_set *find_set(const pmpkg_t *pkg) {
  for (unsigned i = 0; i < loaded_count; ++i)
    if (loaded[i]->pkg == pkg) return loaded[i];
  return NULL;
}

const struct pm_archive *pm_loaded_archive(const pmpkg_t *pkg) {
  const struct file_set *set = find_set(pkg);
  return set ? &set->payload : NULL;
}

// A file query streams archives. Drop its sidecar before alpm_pkg_free
// so reusing the package address cannot select a previous archive.
void pm_detach_archive(const pmpkg_t *pkg) {
  for (unsigned i = 0; i < loaded_count; ++i) {
    if (loaded[i]->pkg != pkg) continue;
    struct file_set *set = loaded[i];
    loaded[i] = loaded[--loaded_count];
    loaded[loaded_count] = NULL;
    free(set);
    return;
  }
}

// Only an initialized, single-user tree may be modified. The /tmp/<dir>
// form is used by the same i386 binary in isolated Linux comparison tests.
static int directory(const char *path) {
  struct stat st;
  return !lstat(path, &st) && S_ISDIR(st.st_mode);
}

int pm_root_valid(void) {
  const char *root = alpm_option_get_root(), *db = alpm_option_get_dbpath();
  char path[PATH_MAX];
  if (!root || !db || (strncmp(root, "/ram/", 5) && strncmp(root, "/tmp/", 5)) ||
      !strcmp(root, "/tmp/") || strlen(root) + 96 >= sizeof path) return 0;
  strcpy(path, root);
  for (char *start = path+1, *p; (p = strchr(start, '/')); start = p+1) {
    *p = 0;
    if (!*start || !strcmp(start, ".") || !strcmp(start, "..") || !directory(path)) return 0;
    *p = '/';
  }
  char *end = path + strlen(root);
  strcpy(end, "bin");
  if (!directory(path)) return 0;
  strcpy(end, "db");
  if (!directory(path)) return 0;
  strcpy(end, "db/");
  if (strcmp(path, db)) return 0;
  strcpy(end, "db/local");
  return directory(path);
}

pmpkg_t *pm_load_package(const char *filename, int full) {
  if (!full || loaded_count == PM_REPO_LIMIT) {
    pm_errno = PM_ERR_PKG_INVALID;
    return NULL;
  }
  struct file_set *set = malloc(sizeof *set);
  if (!set) { pm_errno = PM_ERR_MEMORY; return NULL; }
  if (pm_read_archive(filename, &set->payload) || !set->payload.count) {
    free(set);
    pm_errno = PM_ERR_PKG_INVALID;
    return NULL;
  }
  pmpkg_t *pkg = _alpm_pkg_new();
  if (!pkg) { free(set); return NULL; }
  pkg->ops = &default_pkg_ops;
  pkg->origin = PKG_FROM_FILE;
  pkg->infolevel = INFRQ_ALL;
  pkg->name = strdup(set->payload.name);
  pkg->version = strdup(set->payload.version);
  // Retain the actual input path across dependency ordering. The scanner
  // reuses its path buffer, and a direct -U path need not match .PKGINFO.
  pkg->filename = strdup(filename);
  pkg->size = set->payload.stored_size;
  if (!pkg->name || !pkg->version || !pkg->filename) goto nomem;
  for (unsigned i = 0; i < set->payload.count; ++i) {
    const struct pm_entry *entry = &set->payload.entries[i];
    char *file = strdup(entry->file);
    if (!file) goto nomem;
    pkg->files = alpm_list_add(pkg->files, file);
    // 3.5.4 returns the old head unchanged if allocating a node fails.
    if (!pkg->files || alpm_list_last(pkg->files)->data != file) {
      free(file);
      goto nomem;
    }
    pkg->isize += entry->size;
  }
  pkg->name_hash = _alpm_hash_sdbm(pkg->name);
  set->pkg = pkg;
  loaded[loaded_count++] = set;
  return pkg;
nomem:
  free(set);
  _alpm_pkg_free(pkg);
  pm_errno = PM_ERR_MEMORY;
  return NULL;
}

static int fail(enum _pmerrno_t code) {
  pm_errno = code;
  return -1;
}

// Require relative, canonical ownership records even from other packages.
// Directory entries may end in a slash. Do not fold aliases during mutation.
int pm_canonical(const char *path) {
  if (!path || !*path) return 0;
  while (*path) {
    const char *end = strchr(path, '/');
    size_t len = end ? (size_t)(end - path) : strlen(path);
    if (!len || (path[0] == '.' && (len == 1 || (len == 2 && path[1] == '.')))) return 0;
    if (!end) break;
    path = end + 1;
  }
  return 1;
}

// A second owner is a conflict even if its payload has gone missing.
// Check every member against each cached file list before creating anything.
static int shared_file(const struct pm_archive *a, pmpkg_t *owner) {
  pmdb_t *db = alpm_option_get_localdb();
  pm_errno = 0;
  for (alpm_list_t *it = alpm_db_get_pkgcache(db); it; it = it->next) {
    if (it->data == owner) continue;
    alpm_list_t *files = alpm_pkg_get_files(it->data);
    if (pm_errno) return 1;
    for (; files; files = files->next) {
      const char *other = files->data;
      if (!pm_canonical(other)) return 1;
      for (unsigned i = 0; i < a->count; ++i) {
        const char *file = a->entries[i].file;
        size_t len = strlen(file);
        if (!strncmp(other, file, len) && (!other[len] || other[len] == '/')) return 1;
      }
    }
  }
  return pm_errno != 0;
}

// Keep the bytes until commit finishes so a later unlink failure can
// restore earlier members. No path in this snapshot comes from a script.
static int read_installed(struct file_set *set, unsigned i, const struct stat *st,
                          unsigned offset) {
  if (!S_ISREG(st->st_mode) || st->st_nlink != 1 || st->st_size <= 0 ||
      st->st_size > (int)(sizeof set->payload.data - offset)) return -1;
  struct pm_entry *entry = &set->payload.entries[i];
  entry->offset = offset;
  entry->size = (unsigned)st->st_size;
  entry->mode = st->st_mode & 07777;
  int fd = open(set->targets[i], O_RDONLY);
  if (fd < 0) return -1;
  unsigned n = 0;
  while (n < entry->size) {
    int count = read(fd, set->payload.data + offset + n, entry->size - n);
    if (count <= 0) break;
    n += count;
  }
  char extra;
  int ok = n == entry->size && read(fd, &extra, 1) == 0;
  return close(fd) || !ok ? -1 : 0;
}

// Do not introduce a cycle through the upgraded package. Walk the
// required packages once each, without recursion on the guest stack.
static int check_requirements(pmdb_t *db, alpm_list_t *cache) {
  const struct file_set *incoming = batch[0];
  if (!incoming->payload.deps.count) return 0;
  unsigned capacity = alpm_list_count(cache) + 1;
  pmpkg_t **queue = calloc(capacity, sizeof *queue);
  if (!queue) return fail(PM_ERR_MEMORY);
  unsigned count = 1;
  queue[0] = incoming->pkg;
  for (unsigned pos = 0; pos < count; ++pos) {
    struct pm_deps current;
    const struct pm_deps *deps = &incoming->payload.deps;
    if (pos) {
      if (pm_db_read_deps(db, queue[pos], &current)) {
        free(queue);
        return fail(PM_ERR_DB_OPEN);
      }
      deps = &current;
    }
    for (unsigned i = 0; i < deps->count; ++i) {
      const char *spec = deps->items[i];
      pmpkg_t *match = alpm_find_satisfier(cache, spec);
      if (pm_errno) { free(queue); return -1; }
      if (!match || match == previous.pkg) {
        if (match) fprintf(stderr, "error: dependency cycle through %s\n", match->name);
        else fprintf(stderr, "error: %s requires %s\n", queue[pos]->name, spec);
        free(queue);
        return fail(PM_ERR_UNSATISFIED_DEPS);
      }
      // A fresh install cannot be required by the previously valid tree.
      if (!previous.pkg) continue;
      unsigned j = 1;
      while (j < count && queue[j] != match) ++j;
      if (j == count) queue[count++] = match;
    }
  }
  free(queue);
  return 0;
}

// Check both directions. During an upgrade the previous package is about
// to leave the cache. Only the incoming version can replace it as provider.
static int check_dependencies(alpm_list_t *add) {
  pmdb_t *db = alpm_option_get_localdb();
  pm_errno = 0;
  alpm_list_t *cache = alpm_db_get_pkgcache(db);
  if (pm_errno) return -1;
  for (alpm_list_t *it = cache; it; it = it->next) {
    pmpkg_t *installed = it->data;
    struct pm_deps current;
    if (installed == previous.pkg) {
      if (pm_db_read_metadata(db, installed, &previous.payload.deps, previous.payload.description))
        return fail(PM_ERR_DB_OPEN);
      continue;
    }
    if (pm_db_read_deps(db, installed, &current)) return fail(PM_ERR_DB_OPEN);
    if (!previous.pkg) continue;
    for (unsigned i = 0; i < current.count; ++i) {
      const char *spec = current.items[i];
      pmpkg_t *match = alpm_find_satisfier(cache, spec);
      if (pm_errno) return -1;
      if (match != previous.pkg) continue;
      if (add) {
        match = alpm_find_satisfier(add, spec);
        if (pm_errno) return -1;
        if (match) continue;
      }
      fprintf(stderr, "error: %s requires %s\n", installed->name, spec);
      return fail(PM_ERR_UNSATISFIED_DEPS);
    }
  }
  return add ? check_requirements(db, cache) : 0;
}

static int owned_before(const struct file_set *owner, const char *path) {
  if (!owner || !owner->pkg) return 0;
  for (unsigned i = 0; i < owner->payload.count; ++i)
    if (!strcmp(path, owner->payload.entries[i].file)) return 1;
  return 0;
}

static int overlapping_paths(const struct file_set *left, const struct file_set *right) {
  for (unsigned i = 0; i < left->payload.count; ++i)
    for (unsigned j = 0; j < right->payload.count; ++j)
      if (!strcmp(left->targets[i], right->targets[j])) return 1;
  return 0;
}

static int prepare_files(struct file_set *set, int snapshot, const struct file_set *owner) {
  pmpkg_t *pkg = set->pkg;
  struct pm_archive *a = &set->payload;
  alpm_list_t *files = alpm_pkg_get_files(pkg);
  if (!files || pkg->backup || !pm_valid_name(pkg->name) || !pm_valid_version(pkg->version) ||
      strlen(pkg->name) >= sizeof a->name || strlen(pkg->version) >= sizeof a->version ||
      !strcmp(pkg->name, "pacman")) return fail(PM_ERR_PKG_INVALID);
  if (snapshot) {
    strcpy(a->name, pkg->name);
    strcpy(a->version, pkg->version);
    a->count = 0;
  }
  unsigned total = 0, i = 0;
  for (; files; files = files->next, ++i) {
    if (i >= PM_MAX_FILES) return fail(PM_ERR_PKG_INVALID);
    struct pm_entry *entry = &a->entries[i];
    const char *file = files->data;
    if (!file || strncmp(file, "bin/", 4) || !pm_valid_name(file + 4) ||
        !strcmp(file, "bin/pacman") || strlen(file) >= sizeof entry->file ||
        (i && strcmp(a->entries[i-1].file, file) >= 0)) return fail(PM_ERR_FILE_CONFLICTS);
    char *path = set->targets[i];
    if ((unsigned)snprintf(path, PATH_MAX, "%s%s", alpm_option_get_root(), file)
        >= PATH_MAX) return fail(PM_ERR_PKG_INVALID_NAME);
    struct stat st;
    if (!snapshot) {
      if (i >= a->count || strcmp(file, entry->file)) return fail(PM_ERR_PKG_INVALID);
      if (!owned_before(owner, file) && (!lstat(path, &st) || errno != ENOENT))
        return fail(PM_ERR_FILE_CONFLICTS);
    } else {
      strcpy(entry->file, file);
      if (lstat(path, &st) || read_installed(set, i, &st, total)) return fail(PM_ERR_PKG_CANT_REMOVE);
      total += entry->size;
      ++a->count;
    }
  }
  if (i != a->count) return fail(PM_ERR_PKG_INVALID);
  // The compact local database has no ISIZE field. Count the actual
  // snapshot bytes, which must match all fingerprints before printing.
  if (snapshot) pkg->isize = total;
  pmpkg_t *prior = owner ? owner->pkg : NULL;
  return shared_file(a, snapshot ? pkg : prior) ? fail(PM_ERR_FILE_CONFLICTS) : 0;
}

// Return the group size for packages outside the explicit removal set.
static unsigned removal_index(struct file_set **sets, unsigned count, const pmpkg_t *pkg) {
  for (unsigned i = 0; i < count; ++i)
    if (sets[i]->pkg == pkg) return i;
  return count;
}

static int prepare_removals(alpm_list_t *list) {
  pmdb_t *db = alpm_option_get_localdb();
  struct file_set *sets[PM_REPO_LIMIT];
  unsigned count = alpm_list_count(list);
  if (count > PM_REPO_LIMIT) {
    fprintf(stderr, "error: at most %u removal targets\n", (unsigned)PM_REPO_LIMIT);
    return fail(PM_ERR_TRANS_TYPE);
  }
  // Reuse the one-package snapshot. Only grouped removals pay for more.
  for (unsigned i = 0; i < count; ++i, list = list->next) {
    struct file_set *set = i ? malloc(sizeof *set) : &previous;
    if (!set) return fail(PM_ERR_MEMORY);
    set->pkg = list->data;
    if (prepare_files(set, 1, NULL)) return -1;
    if (pm_db_read_metadata(db, set->pkg, &set->payload.deps, set->payload.description))
      return fail(PM_ERR_DB_OPEN);
    if (pm_db_verify(db, set->pkg, &set->payload)) return fail(PM_ERR_DB_REMOVE);
    sets[i] = set;
  }

  // A consumer outside the transaction blocks removal. Within the group
  // remember consumer -> provider edges for stable dependency ordering.
  unsigned char needs[PM_REPO_LIMIT][PM_REPO_LIMIT];
  memset(needs, 0, sizeof needs);
  pm_errno = 0;
  alpm_list_t *cache = alpm_db_get_pkgcache(db);
  if (pm_errno) return -1;
  for (alpm_list_t *it = cache; it; it = it->next) {
    pmpkg_t *pkg = it->data;
    unsigned from = removal_index(sets, count, pkg);
    struct pm_deps extra;
    struct pm_deps *deps = from < count ? &sets[from]->payload.deps : &extra;
    if (from == count && pm_db_read_deps(db, pkg, deps)) return fail(PM_ERR_DB_OPEN);
    for (unsigned j = 0; j < deps->count; ++j) {
      const char *spec = deps->items[j];
      pmpkg_t *provider = alpm_find_satisfier(cache, spec);
      if (pm_errno) return -1;
      unsigned to = removal_index(sets, count, provider);
      if (to == count) continue;
      if (from == count) {
        fprintf(stderr, "error: %s requires %s\n", pkg->name, spec);
        return fail(PM_ERR_UNSATISFIED_DEPS);
      }
      needs[from][to] = 1;
    }
  }

  // At most eight nodes. Preserve argument order among eligible leaves.
  batch_count = 0;
  while (batch_count < count) {
    unsigned i;
    for (i = 0; i < count; ++i) {
      if (!sets[i]) continue;
      unsigned j = 0;
      while (j < count && (!sets[j] || !needs[j][i])) ++j;
      if (j == count) break;
    }
    if (i == count) return fail(PM_ERR_UNSATISFIED_DEPS);
    batch[batch_count++] = sets[i];
    sets[i] = NULL;
  }
  return 0;
}

// An upgrade keeps old snapshots for replacements and NULL for fresh
// dependencies. Unchanged packages participate in the final graph too.
static struct file_set *replaced[PM_REPO_LIMIT];

struct upgrade_node {
  pmpkg_t *pkg;
  struct file_set *before, *after;
  unsigned requires[PM_MAX_DEPS], count, done;
};

static int snapshot_upgrade(pmdb_t *db, struct upgrade_node *node, pmpkg_t *old,
                            pmpkg_t *candidate, unsigned index) {
  struct file_set *before = NULL;
  struct file_set *after = find_set(candidate);
  if (!after || old == candidate) return fail(PM_ERR_PKG_INVALID);
  if (old) {
    before = index ? malloc(sizeof *before) : &previous;
    if (!before) return fail(PM_ERR_MEMORY);
    before->pkg = old;
    if (prepare_files(before, 1, NULL)) return -1;
    if (pm_db_read_metadata(db, old, &before->payload.deps, before->payload.description))
      return fail(PM_ERR_DB_OPEN);
    if (pm_db_verify(db, old, &before->payload)) return fail(PM_ERR_DB_REMOVE);
  }
  // Only the same owner can keep a path. Even a simultaneous replacement
  // cannot take another package's old path during rollback.
  if (prepare_files(after, 0, before)) return -1;
  char path[PATH_MAX];
  struct stat st;
  if ((unsigned)snprintf(path, sizeof path, "%slocal/%s-%s", alpm_option_get_dbpath(),
                         candidate->name, candidate->version) >= sizeof path ||
      !lstat(path, &st) || errno != ENOENT) return fail(PM_ERR_FILE_CONFLICTS);
  candidate->reason = old ? alpm_pkg_get_reason(old) : PM_PKG_REASON_DEPEND;
  node->before = before;
  node->after = after;
  return 0;
}

static int order_upgrades(pmdb_t *db, alpm_list_t *list, struct upgrade_node *nodes,
                          alpm_list_t *future, unsigned count) {
  // Resolve against exactly one final version per installed name. Looking
  // at both versions could let a removed provider satisfy an old consumer.
  for (unsigned i = 0; i < count; ++i) {
    struct upgrade_node *node = nodes + i;
    struct pm_deps current;
    const struct pm_deps *deps;
    if (node->after) deps = &node->after->payload.deps;
    else {
      if (pm_db_read_deps(db, node->pkg, &current)) return fail(PM_ERR_DB_OPEN);
      deps = &current;
    }
    for (unsigned j = 0; j < deps->count; ++j) {
      const char *spec = deps->items[j];
      pm_errno = 0;
      pmpkg_t *provider = alpm_find_satisfier(future, spec);
      if (pm_errno) return -1;
      unsigned k = 0;
      while (k < count && nodes[k].pkg != provider) ++k;
      if (k == count) {
        fprintf(stderr, "error: %s requires %s\n", node->pkg->name, spec);
        return fail(PM_ERR_UNSATISFIED_DEPS);
      }
      node->requires[node->count++] = k;
    }
  }

  // The local cache is sorted by name. Pick the first eligible package
  // each time, including dependencies reached via unchanged consumers.
  for (unsigned done = 0; done < count; ++done) {
    unsigned i;
    for (i = 0; i < count; ++i) {
      if (nodes[i].done) continue;
      unsigned j = 0;
      while (j < nodes[i].count && nodes[nodes[i].requires[j]].done) ++j;
      if (j == nodes[i].count) break;
    }
    if (i == count) {
      fprintf(stderr, "error: dependency cycle in offline upgrade\n");
      return fail(PM_ERR_UNSATISFIED_DEPS);
    }
    nodes[i].done = 1;
    if (!nodes[i].after) continue;
    if (batch_count >= PM_REPO_LIMIT || !list) return fail(PM_ERR_TRANS_TYPE);
    replaced[batch_count] = nodes[i].before;
    batch[batch_count++] = nodes[i].after;
    list->data = nodes[i].pkg;
    list = list->next;
  }
  return list ? fail(PM_ERR_TRANS_TYPE) : 0;
}

static int append_candidate(alpm_list_t **list, pmpkg_t *pkg) {
  *list = alpm_list_add(*list, pkg);
  if (!*list || alpm_list_last(*list)->data != pkg) return fail(PM_ERR_MEMORY);
  return 0;
}

// Walk incoming packages only, extending the same transaction in discovery
// order. An unchanged local record must never initiate an unrelated install.
// Each archive has a unique name. Missing versions of names already in
// the final cache are conflicts, not permission to downgrade or add twice.
static int expand_upgrades(alpm_list_t *list, alpm_list_t **future) {
  pm_errno = 0;
  alpm_list_t *repo = pm_upgrade_cache();
  if (!repo || pm_errno) return fail(PM_ERR_DB_OPEN);
  unsigned visited = 0;
  for (alpm_list_t *it = list; it; it = it->next) {
    pmpkg_t *pkg = it->data;
    const struct pm_archive *archive = pm_loaded_archive(pkg);
    if (!archive || ++visited > PM_REPO_LIMIT) return fail(PM_ERR_PKG_INVALID);
    for (unsigned j = 0; j < archive->deps.count; ++j) {
      const char *spec = archive->deps.items[j];
      pm_errno = 0;
      pmpkg_t *dep = alpm_find_satisfier(*future, spec);
      if (pm_errno) return -1;
      if (dep) continue;
      dep = alpm_find_satisfier(repo, spec);
      if (pm_errno) return -1;
      if (!dep || _alpm_pkg_find(*future, dep->name)) {
        fprintf(stderr, "error: %s requires %s\n", pkg->name, spec);
        return fail(PM_ERR_UNSATISFIED_DEPS);
      }
      // list already contains an upgrade. Appending keeps its head and
      // makes each new node visible to libalpm for print and release.
      if (append_candidate(&list, dep) || append_candidate(future, dep)) return -1;
    }
  }
  return 0;
}

static int prepare_upgrades(alpm_list_t *list) {
  pmdb_t *db = alpm_option_get_localdb();
  pm_errno = 0;
  alpm_list_t *cache = alpm_db_get_pkgcache(db);
  if (!cache || pm_errno) return fail(PM_ERR_DB_OPEN);
  alpm_list_t *future = NULL;
  struct upgrade_node *nodes = NULL;
  int result = -1;
  for (alpm_list_t *it = cache; it; it = it->next) {
    pmpkg_t *old = it->data;
    pmpkg_t *pkg = _alpm_pkg_find(list, old->name);
    if (append_candidate(&future, pkg ? pkg : old)) goto out;
  }
  if (expand_upgrades(list, &future)) goto out;
  unsigned count = alpm_list_count(future);
  nodes = calloc(count, sizeof *nodes);
  if (!nodes) { pm_errno = PM_ERR_MEMORY; goto out; }
  unsigned i = 0, changed = 0;
  // The first nodes mirror the installed cache. New dependencies have
  // no previous owner and must pass the full exclusive-create checks.
  alpm_list_t *prior = cache;
  for (alpm_list_t *it = future; it; it = it->next, ++i) {
    pmpkg_t *pkg = it->data;
    pmpkg_t *old = prior ? prior->data : NULL;
    if (prior) prior = prior->next;
    nodes[i].pkg = pkg;
    if (pkg == old) continue;
    if (changed == PM_REPO_LIMIT) { pm_errno = PM_ERR_TRANS_TYPE; goto out; }
    if (snapshot_upgrade(db, &nodes[i], old, pkg, changed++)) goto out;
    for (unsigned j = 0; j < i; ++j) {
      if (nodes[j].after && overlapping_paths(nodes[j].after, nodes[i].after)) {
        pm_errno = PM_ERR_FILE_CONFLICTS;
        goto out;
      }
    }
  }
  result = order_upgrades(db, list, nodes, future, count);
out:
  alpm_list_free(future);
  free(nodes);
  return result;
}

int pm_prepare_local(pmtrans_t *trans) {
  alpm_list_t *list = trans->add ? trans->add : trans->remove;
  if (!list || (trans->remove && trans->add)) return fail(PM_ERR_TRANS_TYPE);
  if (pm_repo_upgrading(trans)) return prepare_upgrades(list);
  if (trans->remove && (trans->flags & PM_TRANS_FLAG_RECURSE)) {
    // Validate all reasons before the first decision. Selected dependencies
    // then pass through the same snapshot and rollback path as named targets.
    pmdb_t *db = alpm_option_get_localdb();
    pm_errno = 0;
    if (pm_query_prepare(list, 0, 0, 1)) return fail(PM_ERR_DB_OPEN);
    _alpm_recursedeps(db, list, 0);
    if (pm_errno) return -1;
  }
  if (trans->remove && list->next) {
    if (prepare_removals(list)) return -1;
    // Publish commit order through alpm_trans_get_remove() only after
    // validating the entire set. The list borrows local cache pointers.
    for (unsigned i = 0; i < batch_count; ++i, list = list->next)
      list->data = batch[i]->pkg;
    return 0;
  }
  pmdb_t *db = alpm_option_get_localdb();
  pm_errno = 0;
  previous.pkg = trans->remove ? list->data : alpm_db_get_pkg(db, alpm_pkg_get_name(list->data));
  if (pm_errno) return -1;
  if (previous.pkg && list->next) return fail(PM_ERR_TRANS_TYPE);
  if (previous.pkg && prepare_files(&previous, 1, NULL)) return -1;

  // Both -S and -U order fresh groups against the installed cache and
  // earlier members. Validate local records and all paths before writing.
  batch_count = 0;
  for (alpm_list_t *it = trans->add; it; it = it->next) {
    struct file_set *set = find_set(it->data);
    if (!set || batch_count == PM_REPO_LIMIT) return fail(PM_ERR_PKG_INVALID);
    if (list->next && alpm_db_get_pkg(db, set->pkg->name)) return fail(PM_ERR_TRANS_DUP_TARGET);
    if (pm_errno || prepare_files(set, 0, &previous)) return -1;
    for (unsigned i = 0; i < batch_count; ++i)
      if (overlapping_paths(batch[i], set)) return fail(PM_ERR_FILE_CONFLICTS);
    batch[batch_count++] = set;
  }
  if (check_dependencies(batch_count == 1 ? trans->add : NULL)) return -1;
  // Like upstream add.c, inherit the installed reason on replacement.
  // check_dependencies has now read the old record, also used for rollback.
  if (previous.pkg && trans->add)
    batch[0]->pkg->reason = alpm_pkg_get_reason(previous.pkg);
  // A preview never reaches remove_files(). Check the old fingerprints
  // here, after loading its dependency records, without probing write modes.
  if ((trans->flags & PM_TRANS_FLAG_NOLOCK) && previous.pkg &&
      pm_db_verify(db, previous.pkg, &previous.payload)) return fail(PM_ERR_PKG_INVALID);
  return 0;
}

// Verify from the same exclusive descriptor before publishing the metadata.
static int matches(int fd, const unsigned char *data, unsigned left) {
  unsigned char buf[512];
  if (lseek(fd, 0, SEEK_SET)) return 0;
  while (left) {
    unsigned size = left < sizeof buf ? left : sizeof buf;
    int n = read(fd, buf, size);
    if (n <= 0 || memcmp(buf, data, (unsigned)n)) return 0;
    data += n;
    left -= (unsigned)n;
  }
  return read(fd, buf, 1) == 0;
}

static int create_file(const struct file_set *set, unsigned i) {
  const struct pm_entry *entry = &set->payload.entries[i];
  const unsigned char *data = set->payload.data + entry->offset;
  int fd = open(set->targets[i], O_CREAT | O_RDWR | O_EXCL, entry->mode);
  if (fd < 0) {
    if (errno == ENOSPC) return fail(PM_ERR_DISK_SPACE);
    return fail(errno == EEXIST ? PM_ERR_FILE_CONFLICTS : PM_ERR_WRITE);
  }
  unsigned n = 0;
  while (n < entry->size) {
    int count = write(fd, data + n, entry->size - n);
    if (count <= 0) break;
    n += count;
  }
  int full = n != entry->size && errno == ENOSPC;
  struct stat st;
  int invalid = n != entry->size || fstat(fd, &st) ||
                (st.st_mode & 07777) != entry->mode || st.st_size != entry->size ||
                !matches(fd, data, entry->size);
  if (!close(fd) && !invalid) return 0;
  if (unlink(set->targets[i])) return fail(PM_ERR_TRANS_ABORT);
  return fail(full ? PM_ERR_DISK_SPACE : PM_ERR_WRITE);
}

static int install_files(pmdb_t *db, const struct file_set *set) {
  unsigned created = 0;
  while (created < set->payload.count && !create_file(set, created)) ++created;
  if (created == set->payload.count) {
    int result = pm_db_write(db, set->pkg, &set->payload);
    if (!result) return 0;
    pm_errno = result == PM_DB_INCOMPLETE ? PM_ERR_TRANS_ABORT : PM_ERR_DB_WRITE;
  }
  while (created) {
    if (unlink(set->targets[--created])) pm_errno = PM_ERR_TRANS_ABORT;
  }
  return -1;
}

// Restore every removed member even if another one cannot be recreated.
// Exclusive creates protect any unexpected file that appeared meanwhile.
static int restore_previous(pmdb_t *db, const struct file_set *set, unsigned count,
                            enum _pmerrno_t cause) {
  while (count) {
    if (create_file(set, --count)) cause = PM_ERR_TRANS_ABORT;
  }
  if (pm_db_write(db, set->pkg, &set->payload)) cause = PM_ERR_TRANS_ABORT;
  return fail(cause);
}

static int remove_files(pmdb_t *db, const struct file_set *set) {
  // Compare both exact records to the entire fresh snapshot before unlink.
  int result = pm_db_remove(db, set->pkg, &set->payload);
  if (result) return fail(result == PM_DB_INCOMPLETE ? PM_ERR_TRANS_ABORT : PM_ERR_DB_REMOVE);
  for (unsigned i = 0; i < set->payload.count; ++i) {
    if (unlink(set->targets[i])) return restore_previous(db, set, i, PM_ERR_PKG_CANT_REMOVE);
  }
  return 0;
}

// A restrictive Linux umask or default ACL can turn every 0755 create
// into a mode mismatch, even during rollback. Probe the actual directory
// before removing anything. The reserved dot name cannot be a member.
static int check_restore_mode(void) {
  char path[PATH_MAX];
  if ((unsigned)snprintf(path, sizeof path, "%sbin/.pm-mode", alpm_option_get_root())
      >= sizeof path) return fail(PM_ERR_PKG_INVALID_NAME);
  int fd = open(path, O_RDWR | O_CREAT | O_EXCL, 0755);
  if (fd < 0) return fail(errno == ENOSPC ? PM_ERR_DISK_SPACE : PM_ERR_WRITE);
  struct stat st;
  int bad = fstat(fd, &st) || (st.st_mode & 07777) != 0755;
  if (close(fd)) bad = 1;
  if (unlink(path)) return fail(PM_ERR_TRANS_ABORT);
  if (bad) {
    fprintf(stderr, "error: cannot preserve package file modes\n");
    return fail(PM_ERR_WRITE);
  }
  return 0;
}

// Earlier dependencies in this transaction are all fresh installations.
// Roll back in reverse order. Stop on an incomplete removal to avoid
// stripping a still-published dependent of its prerequisites.
static int rollback_batch(pmdb_t *db, unsigned count, enum _pmerrno_t cause) {
  while (count) {
    const struct file_set *set = batch[--count];
    if (pm_db_remove(db, set->pkg, &set->payload)) return fail(PM_ERR_TRANS_ABORT);
    for (unsigned i = 0; i < set->payload.count; ++i)
      if (unlink(set->targets[i])) return fail(PM_ERR_TRANS_ABORT);
  }
  return fail(cause);
}

// Stage all old bytes before the first unlink. Free old versions in
// reverse order so growing replacements can use space from the group.
// Each failed member cleans up its own partial write or removal.
static int commit_upgrades(pmdb_t *db, pmtrans_t *trans) {
  unsigned first = batch_count;
  while (first) {
    if (replaced[first - 1] && remove_files(db, replaced[first - 1])) goto restore;
    --first;
  }
  for (unsigned i = 0; i < batch_count; ++i) {
    // Apply named --asdeps/--asexplicit only to incoming records.
    // The snapshots retain their old reasons if a later write fails.
    pm_apply_reason(trans, batch[i]->pkg);
    if (install_files(db, batch[i])) {
      rollback_batch(db, i, pm_errno);
      goto restore;
    }
  }
  for (unsigned i = 0; i < batch_count; ++i)
    printf("%s %s %s\n", replaced[i] ? "upgraded" : "installed",
           batch[i]->pkg->name, batch[i]->pkg->version);
  return 0;
restore:
  // Exclusive creates protect an unexpected path after an incomplete
  // rollback. Continue restoring the other packages even after a fault.
  for (unsigned i = first; i < batch_count; ++i)
    if (replaced[i]) restore_previous(db, replaced[i], replaced[i]->payload.count, pm_errno);
  return -1;
}

int pm_commit_local(pmtrans_t *trans) {
  pmdb_t *db = alpm_option_get_localdb();
  if (previous.pkg && check_restore_mode()) return -1;
  if (pm_repo_upgrading(trans)) return commit_upgrades(db, trans);
  if (trans->remove) {
    if (!trans->remove->next) batch[batch_count++] = &previous;
    for (unsigned i = 0; i < batch_count; ++i) {
      if (!remove_files(db, batch[i])) continue;
      // The failing member has handled its own partial removal. Restore
      // earlier providers before their consumers, even after another fault.
      while (i) {
        const struct file_set *set = batch[--i];
        restore_previous(db, set, set->payload.count, pm_errno);
      }
      return -1;
    }
    for (unsigned i = 0; i < batch_count; ++i)
      printf("removed %s %s\n", batch[i]->pkg->name, batch[i]->pkg->version);
    return 0;
  }
  if (previous.pkg && remove_files(db, &previous)) return -1;
  for (unsigned i = 0; i < batch_count; ++i) {
    // Only incoming packages get the override. Keep the rollback snapshot
    // intact even when the replacement changes the installation reason.
    pm_apply_reason(trans, batch[i]->pkg);
    if (!install_files(db, batch[i])) continue;
    if (previous.pkg) return restore_previous(db, &previous, previous.payload.count, pm_errno);
    return rollback_batch(db, i, pm_errno);
  }
  // Never announce a partial install that could still be rolled back.
  for (unsigned i = 0; i < batch_count; ++i) {
    const pmpkg_t *pkg = batch[i]->pkg;
    printf("%s %s %s\n", previous.pkg ? "upgraded" : "installed", pkg->name, pkg->version);
  }
  return 0;
}
