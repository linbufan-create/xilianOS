# SPDX-License-Identifier: GPL-3.0-only
"""Upstream transaction states, database lock and target lists for RAMFS."""
from hashlib import sha256
from pathlib import Path


HASHES = {
    "trans": "56dd9f01e616028507a983d73909ee9d1b56766ab3f86fc76cca49212b81e306",
    "add": "984e3174ed5b4d2d921050e56e26ad915174c0a2e95e7e99c2de56db2af42262",
    "remove": "d069c993c5f721a3749baa0a2f80af27b6a711391acd71ad544da10cd70ea0bd",
    "be_package": "6205f6afa15de0749c0899edba5522585e10d8958017c54cf8091f2cf4223ff2",
}


def prepare(src: Path, out: Path) -> list[Path]:
    units = []

    def select(name, *parts):
        data = (src / "lib/libalpm" / (name + ".c")).read_bytes()
        if sha256(data).hexdigest() != HASHES[name]:
            raise ValueError("unexpected libalpm " + name)
        lines = data.decode("utf-8").splitlines(keepends=True)
        path = out / f"alpm_{name}.c"
        with path.open("x", encoding="utf-8", newline="\n") as stream:
            for part in parts:
                if isinstance(part, str):
                    stream.write('#line 1 "XilianOS transaction port"\n' + part + "\n")
                else:
                    start, end = part
                    stream.write(f'#line {start} "lib/libalpm/{name}.c"\n')
                    stream.writelines(lines[start-1:end])
        units.append(path)

    # The root already contains an initialized local DB. O_EXCL is the lock,
    # without PID text or fsync. Remove only a lock successfully created here.
    select("trans", (1, 31), (33, 48), '#include "transaction.h"', (55, 58),
           (61, 61), "if(!pm_root_valid()) return(-1);", (76, 76),
           "if(fd < 0) return(-1);",
           "if(close(fd)) { unlink(handle->lockfile); return(-1); }",
           # The NOLOCK print path owns no lock on any error exit.
           (84, 85), (89, 91), (96, 125),
           "if(!(flags & PM_TRANS_FLAG_NOLOCK)) remove_lock(handle);", (126, 141),
           "if(!(flags & PM_TRANS_FLAG_NOLOCK)) remove_lock(handle);", (143, 143),
           "handle->trans = NULL;", (144, 148),
           # The local adapter preflights both versions under the lock
           # before the transaction enters the commit state.
           (175, 195), "if(pm_prepare_local(trans)) return(-1);",
           (216, 244), "(void)data;", "if(pm_commit_local(trans)) return(-1);",
           (257, 260), (282, 303), "RET_ERR(PM_ERR_HANDLE_LOCK, -1);",
           (308, 335), "alpm_list_free_inner(trans->add, (alpm_list_fn_free)_alpm_pkg_free);",
           # Removal borrows the local cache entry until alpm_release().
           (337, 337), (339, 344), (458, 474))
    select("add", (1, 30), (38, 83),
           "if(!db_local->pkgcache) RET_ERR(PM_ERR_DB_OPEN, -1);",
           # Keep the upstream equal-version skip for --needed. Fail on a
           # comparison error. This port rejects reinstalls and downgrades.
           (84, 86), "pm_errno = 0;", (87, 87),
           "if(pm_errno) return(-1);", (89, 94), "} }",
           "if(cmp <= 0) RET_ERR(PM_ERR_TRANS_DUP_TARGET, -1);", "}",
           (106, 110),
           # A failed later append leaves the original non-empty list intact.
           "if(!trans->add || alpm_list_last(trans->add)->data != pkg) RET_ERR(PM_ERR_MEMORY, -1);",
           (112, 113), '#include "transaction.h"',
           "void pm_apply_reason(pmtrans_t *trans, pmpkg_t *newpkg) {", (528, 533), "}")
    select("remove", (1, 70), "trans->remove = alpm_list_add(trans->remove, pkg);",
           # Like add, a failed append can return the original list.
           "if(!trans->remove || alpm_list_last(trans->remove)->data != pkg) RET_ERR(PM_ERR_MEMORY, -1);",
           (72, 73))
    select("be_package", (1, 27), (32, 37),
           '#include "transaction.h"\n#define pkg_load pm_load_package', (370, 386))
    return units
