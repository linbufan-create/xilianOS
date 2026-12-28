// SPDX-License-Identifier: GPL-3.0-only
#ifndef WORD_STATS_H
#define WORD_STATS_H

struct word {
  char text[64];
  unsigned length;
};

unsigned count_vowels(struct word word);

#endif
