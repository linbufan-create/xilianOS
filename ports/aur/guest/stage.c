// SPDX-License-Identifier: GPL-3.0-only
// Load two raw build inputs. This ELF contains no finished package.
#include "files.h"
#include "inputs.h"

int main(void) {
  if (create_verified(SOURCE, srcinfo, sizeof srcinfo)) {
    if (create_verified(PAYLOAD, program, sizeof program)) {
      puts("Staged " SOURCE " and " PAYLOAD);
      return 0;
    }
    if (unlink(SOURCE)) puts("Check " SOURCE);
  }
  puts("Input staging refused");
  return 1;
}
