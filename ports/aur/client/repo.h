// SPDX-License-Identifier: GPL-3.0-only
// Local trusted snapshots only. Paths are formed from validated package names.
#pragma once
#include "../guest/files.h"

#define REPO "/ram/aur"
#define OUT "/ram/src"
enum { MAX_PACKAGES = 12, MAX_DEPTH = 6, MAX_NAME = 23, MAX_PATH = 128 };

int extract(const char **names, unsigned count);
