// SPDX-License-Identifier: GPL-3.0-only
// Never mistake pacman's private configuration for an upstream project header.
#pragma once
#ifdef XOS_AC_CONFIG
#include <xos_autoconf.h>
#else
#error "Missing project config.h. A configured source tree needs a reviewed recipe."
#endif
