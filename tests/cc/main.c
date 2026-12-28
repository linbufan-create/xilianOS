// SPDX-License-Identifier: GPL-3.0-only
#include <stdio.h>
#include <string.h>
#include "stats.h"

int main(int argc, char **argv) {
  static struct word word;
  if (argc != 2 || strlen(argv[1]) >= sizeof word.text) {
    puts("usage: words TEXT");
    return 2;
  }
  word.length = (unsigned)strlen(argv[1]);
  memcpy(word.text, argv[1], word.length + 1);
  return printf("%s: %u bytes, %u vowels\n", word.text, word.length, count_vowels(word)) < 0;
}
