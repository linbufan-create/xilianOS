// SPDX-License-Identifier: GPL-3.0-only
#pragma once

enum { PM_MAX_FILES = 8, PM_MAX_PAYLOAD = 96 * 1024 };
enum { PM_MAX_DEPS = 8, PM_DEP_LEN = 49, PM_DESCRIPTION_LEN = 128 };

struct pm_deps {
  unsigned count;
  char items[PM_MAX_DEPS][PM_DEP_LEN];
};

struct pm_entry {
  char file[32]; // Includes the "bin/" prefix.
  unsigned size, mode, offset;
};

struct pm_archive {
  char name[24], version[24];
  char arch[8], description[PM_DESCRIPTION_LEN];
  unsigned stored_size; // Bytes read from the archive before decompression.
  unsigned size; // Sum of extracted file sizes, even without a declared size.
  unsigned count;
  // Entries are sorted by filename. Payload bytes stay in archive order.
  struct pm_entry entries[PM_MAX_FILES];
  unsigned char data[PM_MAX_PAYLOAD];
  struct pm_deps deps;
};

// Validators require NUL-terminated strings. Callers enforce field lengths.
int pm_valid_text(const char *s);
int pm_valid_name(const char *s);
int pm_valid_version(const char *s);

// Initialize count to zero. A failed append leaves the list unchanged.
int pm_add_dep(struct pm_deps *deps, const char *spec);
int pm_depends_on_self(const struct pm_deps *deps, const char *name);

// Use static storage for out. Only consume the result when this returns 0.
int pm_read_archive(const char *path, struct pm_archive *out);
