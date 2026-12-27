// SPDX-License-Identifier: GPL-3.0-only
#pragma once

struct pm_archive {
  char name[24], version[24], file[32]; // file includes the "bin/" prefix
  unsigned size, mode;
  unsigned char data[65536];
};

// Validators require NUL-terminated strings. Callers enforce field lengths.
int pm_valid_name(const char *s);
int pm_valid_version(const char *s);

// Use static storage for out. Only consume the result when this returns 0.
int pm_read_archive(const char *path, struct pm_archive *out);
