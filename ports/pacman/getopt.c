// SPDX-License-Identifier: GPL-3.0-only
// pacman makes two passes over the same argv. Require options before targets
// and exact long names. Never reorder or mutate the Linux entry stack.
#include <getopt.h>
#include <stdio.h>
#include <string.h>

int optind = 1;
char *optarg;
static char *next;

static int invalid(const char *arg) {
  fprintf(stderr, "invalid option or missing argument: %s\n", arg);
  next = NULL;
  return '?';
}

int getopt_long(int argc, char *const *argv, const char *spec,
                const struct option *options, int *index) {
  optarg = NULL;
  if (!next || !*next) {
    next = NULL;
    if (optind >= argc) return -1;
    char *arg = argv[optind];
    if (arg[0] != '-' || !arg[1]) return -1;
    ++optind;
    if (arg[1] == '-') {
      if (!arg[2]) return -1;
      char *value = strchr(arg + 2, '=');
      size_t n = value ? (size_t)(value - (arg + 2)) : strlen(arg + 2);
      for (int i = 0; options[i].name; ++i) {
        const struct option *o = options + i;
        if (strlen(o->name) != n || strncmp(o->name, arg + 2, n)) continue;
        if (value) {
          if (o->has_arg == no_argument) return invalid(arg);
          optarg = value + 1;
        } else if (o->has_arg == required_argument) {
          if (optind == argc) return invalid(arg);
          optarg = argv[optind++];
        }
        if (index) *index = i;
        if (!o->flag) return o->val;
        *o->flag = o->val;
        return 0;
      }
      return invalid(arg);
    }
    next = arg + 1;
  }
  int key = (unsigned char)*next++;
  const char *p = strchr(spec, key);
  if (!p || key == ':') return invalid(argv[optind-1]);
  if (p[1] == ':') {
    if (*next) optarg = next;
    else if (p[2] != ':') {
      if (optind == argc) return invalid(argv[optind-1]);
      optarg = argv[optind++];
    }
    next = NULL;
  }
  return key;
}
