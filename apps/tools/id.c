// SPDX-License-Identifier: GPL-3.0-only
// Report numeric effective IDs. There is no user or group database.
#include "tool.h"

int tool_main(int argc, char **argv) {
  int user = argc == 2 && option(argv[1], 'u');
  int group = argc == 2 && option(argv[1], 'g');
  if (argc != 1 && !user && !group) return error("Usage: id [-u|-g]\n", 2);
  u32 uid = call(201, 0, 0, 0);
  u32 gid = call(202, 0, 0, 0);
  if (uid >= (u32)-4095 || gid >= (u32)-4095) return error("id: query failed\n", 1);
  if (argc == 1) out("uid=");
  if (!group) number(uid);
  if (argc == 1) out(" gid=");
  if (!user) number(gid);
  out("\n");
  return 0;
}
