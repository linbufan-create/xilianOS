// SPDX-License-Identifier: GPL-3.0-only
#pragma once
#include <alpm.h>

int pm_root_valid(void);
pmpkg_t *pm_load_package(const char *filename, int full);
int pm_prepare_local(pmtrans_t *trans);
int pm_commit_local(pmtrans_t *trans);
