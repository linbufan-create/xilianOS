// SPDX-License-Identifier: GPL-3.0-only
#pragma once
#include <alpm.h>

enum { PM_REPO_LIMIT = 8 };
struct pm_archive;
int pm_repo_scan(alpm_list_t **packages);
// Borrow the single offline sync database until alpm_release().
int pm_repo_open_view(alpm_list_t **dbs);
int pm_repo_begin_upgrade(pmtrans_t *trans, alpm_list_t **dbs);
int pm_repo_upgrading(const pmtrans_t *trans);
alpm_list_t *pm_upgrade_cache(void);
void pm_repo_release_targets(pmtrans_t *trans);
int pm_search_terms(alpm_list_t *terms);
int pm_search_match(alpm_list_t *terms, const char *name, const char *description);
int pm_repo_search(alpm_list_t *terms, alpm_list_t **packages);
int pm_repo_add(alpm_list_t *targets, int needed);
int pm_order_archives(alpm_list_t *packages);
int pm_valid_print_format(const char *format);
enum pm_plan_source { PM_PLAN_SYNC, PM_PLAN_FILE, PM_PLAN_REMOVE };
void pm_print_package(pmpkg_t *pkg, const char *format, enum pm_plan_source source);
const struct pm_archive *pm_loaded_archive(const pmpkg_t *pkg);

int pm_root_valid(void);
int pm_canonical(const char *path);
pmpkg_t *pm_load_package(const char *filename, int full);
void pm_detach_archive(const pmpkg_t *pkg);
int pm_prepare_local(pmtrans_t *trans);
void pm_apply_reason(pmtrans_t *trans, pmpkg_t *newpkg);
int pm_commit_local(pmtrans_t *trans);
