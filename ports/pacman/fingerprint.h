// SPDX-License-Identifier: GPL-3.0-only
#pragma once

// pacman itself is staged by the RAMFS initializer, outside the archive
// payload budget. Its two paths are never targets of a package transaction.
#define PM_BOOT_SIZE_MAX 3145728u
#define PM_BOOT_CONFIG "[options]\n"

// FNV-1a detects changes. It does not authenticate packages.
#define PM_CHECKSUM_INIT 2166136261u
static inline unsigned pm_checksum_update(unsigned sum, const unsigned char *bytes,
                                          unsigned length) {
  for (unsigned i = 0; i < length; ++i) sum = (sum ^ bytes[i]) * 16777619u;
  return sum;
}
