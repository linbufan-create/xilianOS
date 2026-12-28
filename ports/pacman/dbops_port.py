# SPDX-License-Identifier: GPL-3.0-only
"""Extend the selected pacman 3.5.4 local backend with bounded transactions."""
from hashlib import sha256
from pathlib import Path


BE_LOCAL = "505bbf3c3251b8bbb04ad045c36d665ff24ad3dbc61a87a57f3496e331173895"


def extend(src: Path, text: str) -> str:
    """Keep upstream local mkdir, DESC/FILES serialization and removal plumbing."""
    data = (src / "lib/libalpm/be_local.c").read_bytes()
    if sha256(data).hexdigest() != BE_LOCAL:
        raise ValueError("unexpected libalpm be_local.c")
    lines = data.decode("utf-8").splitlines(keepends=True)

    def upstream(first, last):
        return f'#line {first} "lib/libalpm/be_local.c"\n' + "".join(lines[first-1:last])

    def port(code):
        return '#line 1 "XilianOS local database"\n' + code + "\n"

    # Bind each operation to its own snapshot. Both records are live during
    # upgrade, and rollback must never use the incoming bytes for the old DB.
    def snapshot(first, last, old, new):
        source = upstream(first, last)
        signature = old + "(pmdb_t *db, pmpkg_t *info)"
        if source.count(signature) != 1:
            raise ValueError(f"unexpected {old} signature")
        return source.replace(signature, new + "(pmdb_t *db, pmpkg_t *info, const struct pm_archive *a)")

    # Fold prepare into write. Make one checked path and require a new package
    # directory. Keep track of exclusive creates even when a write is short.
    unit = [text, port('#define XOS_LOCAL_DB_IMPL\n#include "dbops.h"'),
            snapshot(720, 721, "_alpm_local_db_prepare", "pm_db_write"),
            upstream(723, 724), upstream(746, 747), upstream(749, 749),
            port("""int created_desc = 0, created_files = 0;
struct pm_db_records records;
pmdbinfrq_t inforeq = INFRQ_DESC | INFRQ_FILES;
pkgpath = pm_db_path(db, info, a, &records);
if(!pkgpath) return(-1);"""),
            upstream(733, 735), port("free(pkgpath); return(-1); }")]

    for stem, start, end, records in (("desc", 768, 777, (778, 779)),
                                       ("files", 869, 878, (879, 885))):
        opening = upstream(start, end).replace('fopen(path, "w")', 'pm_db_create(path)')
        unit += [opening, port(f"created_{stem} = 1;"), upstream(*records)]
        if stem == "desc":
            # Keep 3.5.4's section delimiters and serialization. The bounded
            # archive stores dependency strings directly, in input order.
            unit += [upstream(830, 833),  # Only dependencies have a REASON field.
                     # Serialize the same immutable bytes during install and rollback.
                     upstream(780, 783).replace("if(info->desc)", "if(a->description[0])")
                                       .replace("info->desc", "a->description"),
                     port("const struct pm_deps *deps = &a->deps;"),
                     upstream(834, 835).replace("info->depends", "deps->count"),
                     port("for(unsigned i = 0; i < deps->count; ++i) {"),
                     upstream(838, 838).replace("depstring", "deps->items[i]"),
                     upstream(840, 842),
                     port("fputs(records.desc + records.marker, fp);")]
        unit += [port("""retval = pm_db_finish(fp);
if(retval) goto cleanup;
}""")]

    unit += [port("""retval = pm_db_checked(pkgpath, &records, 0);
cleanup:
if(retval) {
    if(created_files) {
        snprintf(path, PATH_MAX, "%sfiles", pkgpath);
        if(unlink(path)) retval = PM_DB_INCOMPLETE;
    }
    if(created_desc) {
        snprintf(path, PATH_MAX, "%sdesc", pkgpath);
        if(unlink(path)) retval = PM_DB_INCOMPLETE;
    }
    if(rmdir(pkgpath)) retval = PM_DB_INCOMPLETE;
}"""), upstream(902, 902), upstream(908, 909),
             snapshot(911, 921, "_alpm_local_db_remove", "pm_db_remove"),
             # Do not use upstream recursive deletion on the guest filesystem.
             port("""struct pm_db_records records;
pkgpath = pm_db_path(db, info, a, &records);
if(!pkgpath) return(-1);
ret = pm_db_checked(pkgpath, &records, 1);"""),
             upstream(925, 925), upstream(929, 930)]
    return "".join(unit)
