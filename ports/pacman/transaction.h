// SPDX-License-Identifier: GPL-3.0-only
#pragma once
#include <alpm.h>

enum { PM_REPO_LIMIT = 8 };
struct pm_deps;
int pm_repo_scan(alpm_list_t **packages);
int pm_repo_add(const char *name);
const struct pm_deps *pm_loaded_deps(const pmpkg_t *pkg);

int pm_root_valid(void);
pmpkg_t *pm_load_package(const char *filename, int full);
int pm_prepare_local(pmtrans_t *trans);
int pm_commit_local(pmtrans_t *trans);
