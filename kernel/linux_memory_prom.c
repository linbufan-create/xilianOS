// SPDX-License-Identifier: GPL-3.0-only
// C2 has no file mappings or mremap. Keep its original page ledger.
#define XOS_SMALL_MAPS
#include "linux_memory.c"
