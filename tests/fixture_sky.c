// SPDX-License-Identifier: GPL-3.0-only
// The synthetic FAT disk embeds extra ELF files. Repaint the same background
// on demand so the 19,200-byte RGB332 cache cannot crowd out ELF staging.
#define XOS_FIXTURE_UNCACHED_SKY
#include "../kernel/ui/sky.c"
