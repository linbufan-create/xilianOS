// SPDX-License-Identifier: GPL-3.0-only
#pragma once
#include <alpm.h>
#include "archive_port.h"

// Free only the returned list nodes. The local cache owns the packages.
alpm_list_t *pm_query_search(pmdb_t *db, alpm_list_t *terms);

// Results are borrowed from the current single-command guest.
int pm_query_prepare(alpm_list_t *installed, int upgrades, int foreign, int need_graph);
pmpkg_t *pm_query_update(pmpkg_t *installed);
int pm_query_check(pmpkg_t *pkg, int quiet);
int pm_query_owner(const char *target, pmpkg_t **owner);
int pm_dep_edge(pmpkg_t *consumer, pmpkg_t *provider);
int pm_query_info(pmpkg_t *pkg, const struct pm_deps **deps, alpm_list_t **required);
