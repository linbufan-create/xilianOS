// SPDX-License-Identifier: GPL-3.0-only
#pragma once

enum { PM_MAX_FILES = 8 };

struct pm_entry {
  char file[32]; // Includes the "bin/" prefix.
  unsigned size, mode, offset;
};

struct pm_archive {
  char name[24], version[24];
  unsigned count;
  // Entries are sorted by filename. Payload bytes stay in archive order.
  struct pm_entry entries[PM_MAX_FILES];
  unsigned char data[65536];
};

// Validators require NUL-terminated strings. Callers enforce field lengths.
int pm_valid_name(const char *s);
int pm_valid_version(const char *s);

// Use static storage for out. Only consume the result when this returns 0.
int pm_read_archive(const char *path, struct pm_archive *out);
