// SPDX-License-Identifier: GPL-3.0-only
// Preserve the 50 KiB C2 shell profile and its relocation-free PIE policy.
#define XOS_NO_PIE_REL
#include "elf32.c"
