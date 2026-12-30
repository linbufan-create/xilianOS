// SPDX-License-Identifier: GPL-3.0-only
// Local trusted snapshots only. Paths are formed from validated package names.
#pragma once
#include "../guest/files.h"

#define REPO "/ram/aur"
#define OUT "/ram/src"
enum { MAX_PACKAGES = 12, MAX_DEPTH = 6, MAX_NAME = 23, MAX_PATH = 128 };

// Bits are indices in dependency-first build order (at most 12 packages).
struct dependencies { unsigned direct, closure; };
int xaur_package(const char *info_text);
int xaur_sync(const char **names, unsigned count,
              const struct dependencies *deps, const char *info);
int discard_sources(void);
int extract(const char **names, unsigned count);
