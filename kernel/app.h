// SPDX-License-Identifier: GPL-3.0-only
#ifndef XOS_RUN_H
#define XOS_RUN_H
void run_app(char *args, int linux_abi, const char *executable);
int pkg_shell(char *line);
void pkg_help(void);
#endif
