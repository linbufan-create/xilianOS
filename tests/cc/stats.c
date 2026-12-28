// SPDX-License-Identifier: GPL-3.0-only
#include "stats.h"

// ASCII letters occupy 26 bits. Ignore punctuation and non-ASCII bytes.
unsigned count_vowels(struct word word) {
  const unsigned long vowels = (1ul << ('a' - 'a')) | (1ul << ('e' - 'a')) |
                               (1ul << ('i' - 'a')) | (1ul << ('o' - 'a')) |
                               (1ul << ('u' - 'a'));
  unsigned count = 0;
  for (unsigned i = 0; i < word.length; ++i) {
    unsigned index = ((unsigned char)word.text[i] | 32u) - 'a';
    if (index >= 26) continue;
    if ((vowels >> index) & 1u) ++count;
  }
  return count;
}
