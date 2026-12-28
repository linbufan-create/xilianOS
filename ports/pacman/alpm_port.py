# SPDX-License-Identifier: GPL-3.0-only
"""Select the local database and transaction backend from verified pacman 3.5.4."""
from hashlib import sha256
from pathlib import Path

import dbops_port
import trans_port


# Inclusive upstream lines, with copyright headers. The digest covers the full
# files in this order, so a source change cannot silently shift a selection.
SELECTION = {
    # Handle lifetime and root, DB path, local database and log options.
    "handle": [(1, 28), (30, 66), (74, 96), (124, 141), (241, 257),
               (259, 267), (295, 375)],
    # Unregister, lookups, paths and package cache. No remote database updates.
    "db": [(1, 31), (33, 44), (65, 96), (209, 231), (270, 297), (301, 366),
           (454, 490), (492, 525), (580, 596)],
    "log": [(1, 34), (91, 103)],  # Callback only, no log file.
    # Local name, version, description, install reason and files accessors, allocation, cleanup and sorting.
    # Dependency records use the bounded local transaction adapter.
    "package": [(1, 43), (49, 62), (95, 97), (106, 106), (117, 117),
                (127, 127), (129, 131), (140, 140), (151, 151), (157, 157), (167, 180),
                (222, 225), (267, 270), (364, 373), (426, 446),
                (449, 451), (457, 461), (485, 492), (496, 501), (506, 535)],
    # Trim, split package names and hash strings.
    "util": [(1, 34), (36, 39), (53, 59), (183, 211), (826, 890)],
    # Local ops, directory traversal, BASE and FILES readers, registration.
    # dbops_port extends these selections with checked writes and removal.
    # The reason and description getters read the validated local snapshot. Skip the
    # upstream LAZY_LOAD of INFRQ_DESC, which this port never registers.
    "be_local": [(1, 48), (74, 87), (89, 90), (140, 141), (143, 144), (208, 221),
                 (300, 300), (302, 304), (313, 313), (323, 323), (329, 329), (351, 546), (671, 697), (706, 718),
                 (932, 1006)],
    "pkghash": [(1, 330)],
    # 3.5.4 literal satisfiers, operator parsing and version comparison.
    # We reject provides and repository metadata in the archive reader.
    "deps": [(1, 33), (35, 44), (231, 256), (349, 371), (373, 386), (409, 455), (470, 543)],
    "version": [(1, 272)],
    # New-version queries and the literal upgrade branch of alpm_sync_sysupgrade.
    # The one configured offline database has no ignored packages or replacers.
    "sync": [(1, 28), (36, 41), (44, 44), (46, 48), (54, 89),
             (91, 123), (129, 131), (148, 149), (199, 204)],
}
SOURCE_SHA256 = "30d323b8db44c443d5eedced1e1a8509e00c43f22dad35e6c75e7268fe89aeae"


def replace_once(text, old, new):
    if text.count(old) != 1:
        raise ValueError(f"unexpected libalpm source around {old!r}")
    return text.replace(old, new)


def local_io(text):
    # readdir returns NULL for both EOF and errors. Never publish a partial
    # package cache after an I/O failure. Keep the separate version scan intact.
    scan, version = text.split("static int local_db_version(")
    # A redirected package directory can hide an owner or a dependent.
    # Reject it in both d_type and fallback scans. The format probe skips
    # unknown entries, leaving the actual cache scan to report the error.
    scan = replace_once(scan, "return(entry->d_type == DT_DIR);",
                        "return(entry->d_type == DT_LNK ? -1 : entry->d_type == DT_DIR);")
    scan = replace_once(scan, """snprintf(buffer, PATH_MAX, "%s/%s", path, entry->d_name);

		if (!stat(buffer, &sbuf)) {
			return(S_ISDIR(sbuf.st_mode));
		}
	}

	return(0);""", """if((unsigned)snprintf(buffer, PATH_MAX, "%s%s", path, entry->d_name) >= PATH_MAX ||
		    lstat(buffer, &sbuf) || S_ISLNK(sbuf.st_mode)) return(-1);
		return(S_ISDIR(sbuf.st_mode));
	}""")
    scan = replace_once(scan, "if(!is_dir(dbpath, ent)) {", """int kind = is_dir(dbpath, ent);
		if(kind < 0) goto db_error;
		if(!kind) {""")
    version = replace_once(version, "if(!is_dir(dbpath, ent)) {", "if(is_dir(dbpath, ent) != 1) {")
    scan = replace_once(scan, "if(fstat(dirfd(dbdir), &buf) != 0) {",
                        "if(fstat(dirfd(dbdir), &buf) != 0) {\n\t\tclosedir(dbdir);")
    scan = replace_once(scan, "est_count = 0;", "errno = 0;\n\t\test_count = 0;")
    scan = replace_once(scan, "rewinddir(dbdir);", """if(!errno) rewinddir(dbdir);
		if(errno) goto db_error;""")
    scan = replace_once(scan, "while((ent = readdir(dbdir))", "while(errno = 0, (ent = readdir(dbdir))")
    # Do not let a malformed directory silently disappear from -T or from
    # the reverse dependency check on removal.
    invalid = "\n\t\t}\n\n\t\t/* duplicated database entries are not allowed */"
    scan = replace_once(scan, "continue;" + invalid, "goto db_error;" + invalid)
    # A duplicate name would otherwise select a version by enumeration order.
    tail = "\n\t\t}\n\n\t\tpkg->origin = PKG_FROM_LOCALDB;"
    scan = replace_once(scan, "continue;" + tail, "goto db_error;" + tail)
    marker = "\n\t\t}\n\n\t\t/* add to the collection */"
    scan = replace_once(scan, "continue;" + marker, "goto db_error;" + marker)
    scan = replace_once(scan, "closedir(dbdir);\n\t\t\tRET_ERR(PM_ERR_MEMORY, -1);",
                        "goto db_error;")
    scan = replace_once(scan, "\n\t\tcount++;", """
		if(db->pkgcache->entries != (size_t)count + 1) {
			_alpm_pkg_free(pkg);
			goto db_error;
		}
		count++;""")
    scan = replace_once(scan, "closedir(dbdir);\n\tif(count > 0)", """if(errno) goto db_error;
	closedir(dbdir);
	if(count > 0)""")
    scan = replace_once(scan, "return(count);", """return(count);
db_error:
	closedir(dbdir);
	if(db->pkgcache) {
		alpm_list_free_inner(db->pkgcache->list, (alpm_list_fn_free)_alpm_pkg_free);
		_alpm_pkghash_free(db->pkgcache);
		db->pkgcache = NULL;
	}
	RET_ERR(PM_ERR_DB_OPEN, -1);""")
    scan = replace_once(scan, "sprintf(pkgpath,", "snprintf(pkgpath, len,")
    scan = replace_once(scan, "if(access(pkgpath, F_OK))", "if(!pkgpath || access(pkgpath, F_OK))")
    scan = replace_once(scan, 'snprintf(path, PATH_MAX, "%sfiles", pkgpath);',
                        'if((unsigned)snprintf(path, PATH_MAX, "%sfiles", pkgpath) >= PATH_MAX) goto error;')
    # 3.5.4 returns the original head on allocation failure. A shortened
    # ownership list could otherwise hide a conflict on a later path.
    for field in ("files", "backup"):
        dest = f"info->{field}"
        append = f"{dest} = alpm_list_add({dest}, linedup);"
        scan = replace_once(scan, append, append + f"""
                    if(!{dest} || alpm_list_last({dest})->data != linedup) {{
                        free(linedup);
                        goto error;
                    }}""")
    # A genuinely empty list is valid. Unknown nonempty records outside the
    # two supported sections and I/O errors must not silently return success.
    scan = replace_once(scan, "\t\t\t}\n\t\t}\n\t\tfclose(fp);\n\t\tfp = NULL;",
                        """			} else if(*line) {
				goto error;
			}
		}
		if(ferror(fp)) goto error;
		fclose(fp);
		fp = NULL;""")
    return scan + "static int local_db_version(" + version


def adapt(name, text):
    if name == "deps":
        # Upstream can_remove_package and _alpm_recursedeps operate on
        # the same validated edges as -Qi. Like alpm_remove_pkg, borrow
        # installed packages from the local cache until alpm_release.
        text = replace_once(text, "static int can_remove_package",
                            '#include "local_query.h"\n#include "transaction.h"\n'
                            '#define _alpm_dep_edge pm_dep_edge\nstatic int can_remove_package')
        text = replace_once(text, "targs = alpm_list_add(targs, _alpm_pkg_dup(deppkg));",
                            """if(alpm_list_count(targs) >= PM_REPO_LIMIT) {
                    fprintf(stderr, "error: at most %u removal targets\\n", (unsigned)PM_REPO_LIMIT);
                    pm_errno = PM_ERR_TRANS_TYPE;
                    return;
                }
                targs = alpm_list_add(targs, deppkg);
                if(!targs || alpm_list_last(targs)->data != deppkg) {
                    pm_errno = PM_ERR_MEMORY;
                    return;
                }""")
        text = replace_once(text, "pmpkg_t *pkg = find_dep_satisfier(pkgs, dep);",
                            "if(!dep) return(NULL);\n\tpmpkg_t *pkg = find_dep_satisfier(pkgs, dep);")
        # No operator means ptr is NULL, not a pointer into the string.
        text = replace_once(text, "ptr - depstring,",
                            "ptr ? (size_t)(ptr - depstring) : strlen(depstring),")
        for call in ("STRNDUP(depend->name", "STRDUP(depend->version"):
            head, tail = text.split(call)
            tail = tail.replace("RET_ERR(PM_ERR_MEMORY, NULL)", """{
                _alpm_dep_free(depend);
                RET_ERR(PM_ERR_MEMORY, NULL);
            }""", 1)
            text = head + call + tail
        return text
    if name == "sync":
        # Start the validated scan after trans_init acquired the writer lock.
        # The sync DB retains ownership even on a partial list allocation.
        text = replace_once(text, "int SYMEXPORT alpm_sync_sysupgrade",
                            '#include "transaction.h"\nint SYMEXPORT alpm_sync_sysupgrade')
        text = replace_once(text, "pmtrans_t *trans;", "alpm_list_t *i, *j;\n    pmtrans_t *trans;")
        text = replace_once(text, "dbs_sync = handle->dbs_sync;",
                            """if(enable_downgrade) RET_ERR(PM_ERR_WRONG_ARGS, -1);
    if(pm_repo_begin_upgrade(trans, &dbs_sync)) RET_ERR(PM_ERR_DB_OPEN, -1);""")
        text = replace_once(text, "if(cmp > 0) {",
                            "if(pm_errno) return(-1);\n                if(cmp > 0) {")
        return replace_once(text, "trans->add = alpm_list_add(trans->add, spkg);",
                            """trans->add = alpm_list_add(trans->add, spkg);
                    if(!trans->add || alpm_list_last(trans->add)->data != spkg)
                        RET_ERR(PM_ERR_MEMORY, -1);""")
    if name == "version":
        # Both levels of the comparator duplicate mutable strings. Propagate
        # OOM through pm_errno so equality cannot be mistaken for success.
        for a, b in (("str1", "str2"), ("full1", "full2")):
            end = f"{b} = strdup(b);"
            text = replace_once(text, end, end + f"""
    if(!{a} || !{b}) {{
        free({a});
        free({b});
        pm_errno = PM_ERR_MEMORY;
        return 0;
    }}""")
        return text
    if name == "pkghash":
        # Exact 70% threshold without floating point. At most 976369 buckets.
        return replace_once(text, "(hash->entries + 1) / MAX_HASH_LOAD > hash->buckets",
                            "(hash->entries + 1) * 10 > hash->buckets * 7")
    if name == "util":
        # The 3.5.4 reverse scan can run before target on malformed names.
        text = replace_once(text, "while (*(end - 1)", "while (end > target && *(end - 1)")
        return replace_once(text, """for(version = end - 1; *version && *version != '-'; version--);
	for(version = version - 1; *version && *version != '-'; version--);""",
                            """if(end == target) return(-1);
	for(version = end - 1; version > target && *version != '-'; version--) {}
	if(version == target || version == end - 1 || version[-1] == '-') return(-1);
	for(version--; version > target && *version != '-'; version--) {}""")
    if name == "db":
        # Keep the upstream setter and same-reason fast path. Populate
        # the cache from a verified snapshot before consulting its reason.
        text = replace_once(text, "int SYMEXPORT alpm_db_set_pkgreason",
                            '#include "dbops.h"\nint SYMEXPORT alpm_db_set_pkgreason')
        text = replace_once(text, "if(alpm_pkg_get_reason(pkg) == reason) {",
                            """char original[PM_DESC_CAP];
    if(pm_db_reason_load(db, pkg, original)) RET_ERR(PM_ERR_DB_OPEN, -1);
    pmpkgreason_t before = alpm_pkg_get_reason(pkg);
    if(before == reason) {""")
        text = replace_once(text, "if(_alpm_local_db_write(db, pkg, INFRQ_DESC)) {",
                            """int status = pm_db_reason_save(db, pkg, original);
    if(status) {
        pkg->reason = before;
        if(status == PM_DB_INCOMPLETE) RET_ERR(PM_ERR_TRANS_ABORT, -1);""")
        if text.count("sprintf(db->_path,") != 2:
            raise ValueError("unexpected database path construction")
        text = replace_once(text, "_alpm_pkghash_free(db->pkgcache);",
                            "_alpm_pkghash_free(db->pkgcache);\n\tdb->pkgcache = NULL;")
        return text.replace("sprintf(db->_path,", "snprintf(db->_path, pathsize,")
    if name == "be_local":
        text = local_io(text)
        # Distinguish a failed file-list read from a valid, empty file list.
        text = replace_once(text, "_alpm_local_db_read(pkg->origin_data.db, pkg, INFRQ_FILES);",
                            """if(_alpm_local_db_read(pkg->origin_data.db, pkg, INFRQ_FILES) != 0) {
			FREELIST(pkg->files);
			FREELIST(pkg->backup);
			RET_ERR(PM_ERR_DB_OPEN, NULL);
		}""")
        text = replace_once(text, "/* bitmask logic here:", """if(inforeq & ~(INFRQ_BASE | INFRQ_FILES)) {
		RET_ERR(PM_ERR_WRONG_ARGS, -1);
	}
	/* bitmask logic here:""")
    return text


def prepare(src: Path, out: Path) -> list[Path]:
    """Emit selected translation units into a private build directory."""
    lib = src / "lib/libalpm"
    sources = {name: (lib / f"{name}.c").read_bytes() for name in SELECTION}
    if sha256(b"".join(sources.values())).hexdigest() != SOURCE_SHA256:
        raise ValueError("libalpm source differs from the verified pacman 3.5.4 release")
    units = [lib / name for name in ("alpm.c", "alpm_list.c", "error.c")]
    for name, ranges in SELECTION.items():
        lines = sources[name].decode("utf-8").splitlines(keepends=True)
        text = "".join(f'#line {first} "lib/libalpm/{name}.c"\n' + "".join(lines[first-1:last])
                       for first, last in ranges)
        unit = out / f"alpm_{name}.c"
        with unit.open("x", encoding="utf-8", newline="\n") as stream:
            text = adapt(name, text)
            if name == "be_local":
                text = dbops_port.extend(src, text)
            stream.write(text)
        units.append(unit)
    return units + trans_port.prepare(src, out)
