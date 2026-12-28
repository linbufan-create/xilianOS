# SPDX-License-Identifier: GPL-3.0-only
"""Select pacman 3.5.4's local package frontend from the verified source tree.

Ranges are inclusive upstream line numbers, not a second implementation of
the CLI. Preserve copyright notices and map diagnostics back to the tarball.
Compile with src/pacman before lib/libalpm on the header search path.
"""
from hashlib import sha256
from pathlib import Path


# Refuse to apply a line selection to another version or a modified file.
HASHES = {
    "database": "74d4a7d8a8ca18102e5a2459096dca2b81fd74bd3c20a001896fad62df0135d5",
    "deptest": "6cdfc53d92cf7a77daa21e94579d19539b7d742413a1a2e11a2afbbd46cd4832",
    "upgrade": "937a5de9569823fe74383b0d66d63f6c2407c53dda3fcd761f0f79ece7a1606a",
    "sync": "205fb842476bb4398c2198823d90fbdfce23c26ae3ed5ad65e64e01d9a77e643",
    "remove": "57d770125fcff3ccecb419348e88103f5ecc14328afe51c4551e8288373af39f",
    "pacman": "2619e0ad682d1c28d6f02a5443fa9c84e9bab93af7199d0502125f97cbe43ed6",
    "query": "c231bbecc7a7a131db049086d28805ad9fad7b72e9fd004edd488cb012a36230",
    "package": "c291d1d59bc157a7d783c966f3c9d5b252b69a196743ac4c5c866be419c75f37",
    "conf": "525bdd20f2702b44fc9483705f80658ef9bf7b27a377ba5c1a6065fc680c26ca",
    "callback": "90ca773ba52ad65a7942c35c271286edca368859f963d460b811c1d57ba99d05",
    "util": "ae620cc6c174e0792667d9bb9fa5cdc5d5eff0782d2c6debe4f2069ac41bb50a",
}


def prepare(src: Path, out: Path) -> list[Path]:
    """Generate independent CLI translation units, leaving upstream untouched."""
    units = []

    def select(name, *parts):
        data = (src / "src/pacman" / (name + ".c")).read_bytes()
        if sha256(data).hexdigest() != HASHES[name]:
            raise ValueError(f"unexpected pacman 3.5.4 source: {name}.c")
        lines = data.decode("utf-8").splitlines(keepends=True)
        path = out / f"cli_{name}.c"
        with path.open("x", encoding="utf-8", newline="\n") as f:
            if not parts:
                f.writelines(lines)
            for part in parts:
                if isinstance(part, str):
                    f.write('#line 1 "XilianOS pacman port"\n' + part + "\n")
                else:
                    start, end = part if isinstance(part, tuple) else (part, part)
                    f.write(f'#line {start} "src/pacman/{name}.c"\n')
                    f.writelines(lines[start-1:end])
        units.append(path)

    select("conf")
    select("database")
    # mbasename, strtrim and the normal (non-progress-bar) log path.
    select("util", (1, 23), (28, 32), 35, (44, 50),
           (53, 55), 57, (63, 65), (73, 87), (184, 191), (298, 326),
           # No terminal width or locale queries in the guest.
           (441, 448), 'printf("%s", string);', (452, 454),
           (456, 458), 461, (463, 468), (471, 472),
           (474, 475), (486, 487), 490, (492, 495),
           # Use upstream print_packages iteration with the single-pass
           # offline formatter. No downloader, URL rewriting or shell.
           '#include "transaction.h"', (620, 622),
           'const char *format = config->print_format ? config->print_format : "%l";',
           """enum pm_plan_source source = config->op == PM_OP_SYNC ? PM_PLAN_SYNC :
        config->op == PM_OP_UPGRADE ? PM_PLAN_FILE : PM_PLAN_REMOVE;""",
           (626, 627), "pm_print_package(pkg, format, source);", (671, 672),
           (997, 1021), (1075, 1078),
           # The library log callback also enters here, bypassing pm_printf.
           # Keep DB errors out of local info, ownership and full-check output.
           """if(!config) return vfprintf(stream, format, args);
if(level == PM_LOG_ERROR && (!config->op || config->op == PM_OP_SYNC || config->op == PM_OP_REMOVE ||
        config->op == PM_OP_UPGRADE || config->op == PM_OP_DATABASE)) stream = stderr;
if(config->op == PM_OP_QUERY && level == PM_LOG_ERROR &&
        (config->op_q_search || config->op_q_isfile || config->op_q_info || config->op_q_owns || config->op_q_check >= 2 ||
         config->op_q_foreign || config->op_q_unrequired || config->op_q_upgrade ||
         config->op_q_deps || config->op_q_explicit)) stream = stderr;""",
           (1079, 1121))
    select("callback", (1, 25), (32, 37), (690, 695), 703, 705)
    # Keep local and sync field labels and ordering for available metadata.
    # Both readers retain direct dependencies as bounded literal strings.
    # The reverse list is borrowed from the local database adapter.
    # Show exact byte counts without requiring floating-point formatting.
    select("package", (1, 25), (31, 36), '#include "transaction.h"',
           '#include "local_query.h"',
           r"""static void display_dependencies(const struct pm_deps *deps)
{
    printf("Depends On     : ");
    if(!deps->count) printf("None");
    for(unsigned i = 0; i < deps->count; ++i)
        printf("%s%s", i ? "  " : "", deps->items[i]);
    printf("\n");
}""",
           (49, 50), (57, 59),
           """const struct pm_deps *deps = NULL;
alpm_list_t *requiredby = NULL;
if(pm_query_info(pkg, &deps, &requiredby)) {
    pm_errno = PM_ERR_DB_OPEN;
    return;
}""",
           (94, 96), "display_dependencies(deps);", (103, 105),
           (142, 143), (147, 155),
           """(void)level;
const struct pm_archive *archive = pm_loaded_archive(pkg);
if(!archive) {
    pm_errno = PM_ERR_PKG_INVALID;
    return;
}""", "if(treename) {", 156, "}", (95, 96),
           r"""display_dependencies(&archive->deps);
printf("Installed Size : %u bytes\n", archive->size);
string_display(_("Architecture   :"), archive->arch);
string_display(_("Description    :"), archive->description);""",
           (142, 143), 159, (232, 251))
    select("query", (1, 38), '#include "local_query.h"', '#include "transaction.h"',
           # Resolve each target against checked local metadata. Keep
           # upstream owner output, target order and no-owner diagnostics.
           (99, 111), 116, (119, 124), 135,
           """const char *filename = alpm_list_getdata(t);
pmpkg_t *info = NULL;
if(pm_query_owner(filename, &info)) {
    ret = 1;
    continue;
}
if(info) {""", 206, "} else {", 229, "ret = 1;", 231, (234, 237),
           # Upstream query_search formatting and cache lifetime. The bounded
           # matcher always returns private nodes, even for an unfiltered list.
           (239, 242), 244, "searchlist = pm_query_search(db_local, targets);",
           (254, 258), (260, 266), 277, (292, 293),
           'const char *desc = alpm_pkg_get_desc(pkg);',
           'printf("%s", desc ? desc : _("None"));',
           (295, 297), 301, (303, 304),
           # Preserve the upstream foreign-name lookup and query filters.
           # Reverse edges and newer candidates are borrowed from a checked
           # snapshot, including when named targets repeat.
           (350, 369), (371, 372),
           """const struct pm_deps *deps;
alpm_list_t *requiredby;
if(pm_query_info(pkg, &deps, &requiredby)) return(0);""",
           (374, 376), (378, 379), (381, 401),
           "if(config->op_q_upgrade && !pm_query_update(pkg)) {", (403, 406),
           # File names in local metadata must stay relative to the chosen root.
           # lstat checks a leaf symlink itself, but would follow any parent link.
           r"""static int safe_relative_path(char *file, size_t rootlen)
{
    char *part = file + rootlen;
    if(!*part || strchr(part, '\\')) return 0;
    while(*part) {
        char *end = strchr(part, '/');
        if(end) *end = 0;
        if(!*part || !strcmp(part, ".") || !strcmp(part, "..")) return 0;
        if(!end) break;
        struct stat st;
        if(lstat(file, &st) == 0 && S_ISLNK(st.st_mode)) return 0;
        *end = '/';
        part = end + 1;
    }
    return 1;
}""",
           # Keep upstream check(), including lstat, quiet output and plurals.
           # An overlong path or failed file-list read cannot count as success.
           (408, 411),
           "if(config->op_q_check == 2) return pm_query_check(pkg, config->quiet);",
           (412, 427), "pm_errno = 0;", (428, 433), "return(1);", (435, 436),
           r"""if(!safe_relative_path(f, rootlen)) {
    pm_fprintf(stderr, PM_LOG_ERROR, "%s: unsafe package path\n", pkgname);
    return(1);
}""",
           (437, 449),
           r"""if(pm_errno) {
    pm_fprintf(stderr, PM_LOG_ERROR, "%s: could not read file list\n", pkgname);
    return(1);
}""",
           # display: package info, file list, existence check or name/version.
           # File and sync info share archive fields. Only sync has a repository.
           (450, 464), "pm_errno = 0;", 465, "dump_pkg_sync(pkg, NULL, 0);",
           (468, 470), "if(pm_errno) return(1);",
           (471, 472), "pm_errno = 0;", 473,
           "if(pm_errno == PM_ERR_DB_OPEN) return(1);", 474, (478, 480),
           # Dispatch --owns first, including its missing-target check.
           (481, 483),
           r"""if(config->op_q_upgrade) {
    printf("%s %s -> %s\n", alpm_pkg_get_name(pkg), alpm_pkg_get_version(pkg),
           alpm_pkg_get_version(pm_query_update(pkg)));
} else""",
           (484, 506), (552, 556), (523, 524),
           # A failed cache load must not turn into "package not found" for
           # each requested name. An empty cache without an error is valid.
           r"""if(!config->op_q_isfile && (config->op_q_info || config->op_q_check == 2 ||
        config->op_q_foreign || config->op_q_upgrade || config->op_q_unrequired ||
        config->op_q_explicit || config->op_q_deps)) {
    pm_errno = 0;
    alpm_list_t *installed = alpm_db_get_pkgcache(db_local);
    if(pm_errno) {
        pm_fprintf(stderr, PM_LOG_ERROR, "cannot read local package database\n");
        return(1);
    }
    if(pm_query_prepare(installed, config->op_q_upgrade, config->op_q_foreign,
                        config->op_q_unrequired || config->op_q_explicit || config->op_q_deps)) return(1);
}""",
           (528, 548), (560, 563),
           # Empty filenames fail before libalpm assigns the output pointer.
           r"""pm_errno = 0;
if(alpm_pkg_load(strname, 1, &pkg)) {
    pm_fprintf(stderr, PM_LOG_ERROR, "cannot load package archive: %s\n", strname);
    ret = 1;
    continue;
}""",
           (565, 583), "pm_detach_archive(pkg);", (584, 594))

    # Retain the upstream -T traversal, reporting order and exit status.
    # Invalid syntax, I/O and allocation errors cannot be reported as a
    # satisfied dependency or an ordinary missing package.
    select("deptest", (1, 33), '#include "archive_port.h"', (35, 43),
           r"""struct pm_deps spec;
spec.count = 0;
if(pm_add_dep(&spec, target)) {
    pm_fprintf(stderr, PM_LOG_ERROR, "invalid dependency: %s\n", target);
    alpm_list_free(deps);
    return(1);
}
pm_errno = 0;""",
           (44, 45),
           """if(!deps || alpm_list_last(deps)->data != target) {
    alpm_list_free(deps);
    return(1);
}""", 46,
           """if(pm_errno) {
    alpm_list_free(deps);
    return(1);
}""", (47, 60))

    # Keep the upstream -U load/add loop. Reorder its borrowed package
    # pointers before prepare without adding targets from a repository.
    select("upgrade", (1, 33), '#include "transaction.h"', (34, 51), (68, 91),
           """if(targets->next && pm_order_archives(alpm_trans_get_add())) {
    trans_release();
    return(1);
}""", (92, 97), (136, 147), (165, 167), (198, 207))
    select("remove", (1, 37), (40, 47), (51, 52), 62,
           (64, 88), "char *targ = target;", (95, 104), (126, 129),
           # Use the prepared libalpm list and the upstream print-only exit.
           (145, 155), (165, 177))
    # A single offline directory replaces the remote sync database loop.
    # Retain sync_list's output and installed-version check. For installs,
    # resolve all names together after sync_trans acquires the transaction lock.
    select("sync", (1, 39), '#include "transaction.h"', '#include "archive_port.h"',
           (301, 316), "static int sync_search(alpm_list_t *targets)", 318,
           "alpm_list_t *j, *ret = NULL;", 322,
           "if(pm_repo_search(targets, &ret)) return(1);",
           "int found = ret != NULL;", 339, (341, 343),
           'printf("%s/%s %s", "offline", alpm_pkg_get_name(pkg),',
           (345, 348), 358, (373, 376),
           """const struct pm_archive *archive = pm_loaded_archive(pkg);
if(!archive) return(1);
printf("%s", archive->description[0] ? archive->description : _("None"));""",
           (378, 380), (387, 389),
           # Keep target order and upstream per-name diagnostics for -Si.
           "static int sync_info(alpm_list_t *targets)", 439,
           "alpm_list_t *i, *k, *packages = NULL;", 441,
           "if(pm_repo_scan(&packages)) return(1);", 444, 446,
           "const char *pkgstr = i->data;",
           "for(k = packages; k; k = alpm_list_next(k)) {", (494, 496),
           "pm_errno = 0;", 'dump_pkg_sync(pkg, "offline", config->op_s_info);',
           "if(pm_errno) return(1);", (498, 501), (503, 505),
           "ret = 1;", 507, 509, (520, 522),
           "static int sync_list(void)", 524, "alpm_list_t *packages = NULL;", 526,
           "if(pm_repo_scan(&packages)) return(1);",
           "for(alpm_list_t *j = packages; j; j = alpm_list_next(j)) {",
           (559, 561), 'printf("%s %s %s", "offline", alpm_pkg_get_name(pkg),',
           (563, 569), (576, 578),
           (736, 741), (743, 749),
           # Pass only the needed bit. Testing a flags word on the i386
           # adapter stack otherwise produces BT on the compact target.
           "if(!config->op_s_upgrade && pm_repo_add(targets, config->flags & PM_TRANS_FLAG_NEEDED)) {",
           (753, 755), 758, (761, 766), (768, 771), (807, 813),
           "if(!config->print) {", 814, "}", (815, 822),
           (838, 840), (873, 890),
           (928, 929), "return(sync_search(targets));", 931,
           (938, 939), "return(sync_info(targets));", (941, 944), "return(sync_list());", 946,
           "return(sync_trans(targets));", 993)
    select("pacman", (1, 31), (34, 35), (49, 62), '#include "archive_port.h"',
           '#include "transaction.h"',
           # Never interpret --search as a destructive --recursive, or
           # --file as --print. The short options remain operation-specific.
           "enum { XOS_OPT_FILE = OP_PRINTFORMAT + 1, XOS_OPT_PRINT, XOS_OPT_RECURSIVE, XOS_OPT_SEARCH,\n       XOS_OPT_UPGRADES, XOS_OPT_SYSUPGRADE };",
           # Restrict help to options actually compiled into this binary.
           r'''static void usage(int op, const char * const myname)
{
    (void)op;
    printf("usage: %s -Q [-klq] [-r ROOT] [-b PATH] [--config FILE] [PACKAGE ...]\n", myname);
    printf("       %s -Qp [-ilq] ARCHIVE [...]  --query --file\n", myname);
    printf("       %s -Qi [PACKAGE ...]      --query --info\n"
           "       %s -Qo [-q] FILE [...]    --query --owns\n", myname, myname);
    printf("       %s -Qe [-tq] [PACKAGE ...]  --query --explicit\n"
           "       %s -Qd [-tq] [PACKAGE ...]  --query --deps\n", myname, myname);
    printf("       %s -Qu [-tq] [PACKAGE ...]  --query --upgrades\n"
           "       %s -Qm [-tq] [PACKAGE ...]  --query --foreign\n"
           "       %s -Qt [-q]  [PACKAGE ...]  --query --unrequired\n", myname, myname, myname);
    printf("       %s -Qkk [-q] [PACKAGE ...]  check installed files against XOS records\n", myname);
    printf("       %s -D --noconfirm (--asdeps|--asexplicit) PACKAGE  --database\n", myname);
    printf("       %s -T [DEPENDENCY ...]\n", myname);
    printf("       %s -Ss [-q] [TERM ...]    --sync --search\n"
           "       %s -Si PACKAGE [...]      --sync --info\n", myname, myname);
    printf("       %s -Sp [--needed] [--print-format FORMAT] PACKAGE [...]  --sync --print\n", myname);
    printf("       %s -Sl [-q]    --sync --list [--quiet]\n"
           "       %s -S --noconfirm [--needed] PACKAGE [...]   (offline install or single upgrade)\n", myname, myname);
    printf("       %s -Sup [--print-format FORMAT]   --sync --sysupgrade --print\n"
           "       %s -Su --noconfirm                (upgrade installed offline packages)\n", myname, myname);
    printf("       %s -Rp [--print-format FORMAT] PACKAGE [...]  --remove --print\n", myname);
    printf("       %s -Up [--print-format FORMAT] ARCHIVE [...]  --upgrade --print\n", myname);
    printf("       %s -U --noconfirm FILE.pkg.tar [...]  (fresh group or single upgrade)\n"
           "       %s -R --noconfirm PACKAGE [...]\n", myname, myname);
    printf("  -Rs, --remove --recursive    remove unneeded dependencies too (-Rsp to preview)\n");
    printf("  --asdeps or --asexplicit    set the install reason for all -S or -U additions\n");
    printf("  -Q --query    local database or archive    -T --deptest\n"
           "  -Qs [TERM ...]    --query --search installed names and descriptions\n"
           "  -q --quiet    -l --list    -k --check    -b --dbpath PATH\n"
           "  -r --root ROOT    -h --help    -V --version\n");
}''',
           (221, 233), (281, 295),  # version, cleanup
           # Defer the default DBPath until both overrides have been parsed.
           (345, 363),
           'ret = snprintf(path, PATH_MAX, "%sdb", alpm_option_get_root());',
           "if(ret < 0 || ret >= PATH_MAX) cleanup(EXIT_FAILURE);",
           (365, 366), "} else if(!config->dbpath) config->dbpath = strdup(DBPATH);",
           "if(!config->dbpath) cleanup(EXIT_FAILURE);",
           (376, 383), (397, 401),
           # Operation, global, query and offline sync options.
           (423, 463), (478, 479),
           "if(!*optarg || strlen(optarg) >= PATH_MAX) return(1);", (480, 483),
           "if(!config->configfile) return(1);", 484, (512, 514),
           "if(!*optarg || strlen(optarg) >= PATH_MAX) return(1);",
           "free(config->dbpath);", 515, "if(!config->dbpath) return(1);",
           516, "case 'r': check_optarg();",
           "if(!*optarg || strlen(optarg) >= PATH_MAX) return(1);",
           "free(config->rootdir); config->rootdir = strdup(optarg);",
           "if(!config->rootdir) return(1);", "break;",
           (519, 532), (534, 536), (538, 539),
           # A repeated -i is unsupported. Saturate both upstream unsigned
           # shorts so long option clusters cannot wrap back to zero.
           "case 'i': config->op_q_info = config->op_q_info ? 2 : 1; break;",
           # 3.5.4 has one level. A second -k enables the local fingerprints.
           "case 'k': if(config->op_q_check < 3) ++config->op_q_check; break;",
           (543, 545), "case XOS_OPT_FILE:", (546, 547), "case XOS_OPT_SEARCH:", (548, 549),
           "case XOS_OPT_UPGRADES:", (550, 554),
           # Share print options across -R/-U/-S. Keep --needed sync-only.
           (556, 559), "case XOS_OPT_PRINT:", (570, 572),
           "if(config->print_format || !pm_valid_print_format(optarg)) return(1);",
           573, "if(!config->print_format) return(1);", (574, 578),
           # Do not enable RECURSEALL. A second -s would also remove explicit packages.
           (580, 584), "case XOS_OPT_RECURSIVE:", (587, 588), "return(1);",
           (590, 593), (595, 605), (607, 608), (615, 625),
           "case 'i': config->op_s_info = config->op_s_info ? 2 : 1; break;",
           (629, 630), "case XOS_OPT_SEARCH:", 631,
           # The long names --upgrades (query) and --sysupgrade (sync)
           # must never dispatch one another. A second -u means downgrade.
           "case XOS_OPT_SYSUPGRADE:", "case 'u': if(config->op_s_upgrade) return(1);",
           "config->op_s_upgrade = 1; break;", (639, 642),
           (644, 653), 'const char *optstring = "DQRSTUVb:dehiklmopqr:stu";',
           (655, 664), (669, 670), (673, 674), (676, 678), 680,
           '{"file", no_argument, 0, XOS_OPT_FILE},',
           '{"print", no_argument, 0, XOS_OPT_PRINT},',
           (683, 684), '{"recursive", no_argument, 0, XOS_OPT_RECURSIVE},',
           '{"search", no_argument, 0, XOS_OPT_SEARCH},',
           687, '{"upgrades", no_argument, 0, XOS_OPT_UPGRADES},',
           '{"sysupgrade", no_argument, 0, XOS_OPT_SYSUPGRADE},',
           (694, 695), 702, (705, 706),
           (708, 781),
           # Never mix an unsupported operation/option pair into stdout.
           r'pm_fprintf(stderr, PM_LOG_ERROR, _("invalid option\n"));', (783, 788),
           "char *target = strdup(argv[optind]);",
           "size_t count = alpm_list_count(pm_targets);",
           "if(!target) return(1);",
           "pm_targets = alpm_list_add(pm_targets, target);",
           "if(alpm_list_count(pm_targets) != count + 1) { free(target); return(1); }",
           (790, 792),
           r"""if(config->op == PM_OP_QUERY &&
        ((config->op_q_search && (config->op_q_isfile || config->op_q_info ||
           config->op_q_owns || config->op_q_check || config->op_q_list ||
           config->op_q_upgrade || config->op_q_foreign || config->op_q_unrequired ||
           config->op_q_explicit || config->op_q_deps)) ||
         (config->op_q_isfile && (config->op_q_owns || config->op_q_check ||
            config->op_q_upgrade || config->op_q_foreign || config->op_q_unrequired ||
            config->op_q_explicit || config->op_q_deps)) ||
         (config->op_q_upgrade && config->op_q_foreign) ||
         (config->op_q_explicit && config->op_q_deps) ||
         ((config->op_q_upgrade || config->op_q_foreign || config->op_q_unrequired ||
           config->op_q_explicit || config->op_q_deps) &&
          (config->op_q_info || config->op_q_owns || config->op_q_check || config->op_q_list)) ||
         config->op_q_info + config->op_q_owns > 1 ||
         (config->op_q_info && config->quiet) || config->op_q_check > 2 ||
         (config->op_q_check == 2 && config->op_q_list) ||
         (!config->op_q_isfile && (config->op_q_info || config->op_q_owns) &&
          (config->op_q_list || config->op_q_check)))) {
    pm_fprintf(stderr, PM_LOG_ERROR, "invalid option: conflicting local query flags\n");
    return(1);
}""",
           r"""if(config->op == PM_OP_REMOVE || config->op == PM_OP_UPGRADE ||
        config->op == PM_OP_SYNC || config->op == PM_OP_DATABASE) {
    /* The local adapter atomically replaces one desc, not a group. */
    if(config->op == PM_OP_DATABASE && (!config->noconfirm || !pm_targets ||
            pm_targets->next || !strcmp(pm_targets->data, "pacman"))) {
        pm_fprintf(stderr, PM_LOG_ERROR, "invalid option: specify --noconfirm and one non-bootstrap package\n");
        return(1);
    }
    /* Reject parent traversal before the guest's lexical normalization. */
    for(const char *p = config->rootdir; p && (p = strchr(p, '/')); ++p) {
        if(p[1] == '.' && p[2] == '.' && (!p[3] || p[3] == '/')) {
            pm_printf(PM_LOG_ERROR, "invalid transaction root\n");
            return(1);
        }
    }
    if(config->op == PM_OP_SYNC && config->op_s_upgrade) {
        if(pm_targets || config->quiet || config->op_q_list || config->op_s_search ||
                config->op_s_info || (config->flags & (PM_TRANS_FLAG_NEEDED |
                PM_TRANS_FLAG_ALLDEPS | PM_TRANS_FLAG_ALLEXPLICIT)) ||
                (!config->print && config->print_format) ||
                (!!config->print == !!config->noconfirm)) {
            pm_fprintf(stderr, PM_LOG_ERROR, "invalid option: use -Sup or -Su --noconfirm without targets\n");
            return(1);
        }
        return(0);
    }
    /* A plan can carry one reason flag. No plan reaches commit. */
    if((config->flags & PM_TRANS_FLAG_ALLDEPS) &&
            (config->flags & PM_TRANS_FLAG_ALLEXPLICIT)) {
        pm_fprintf(stderr, PM_LOG_ERROR, "invalid option: conflicting install reasons\n");
        return(1);
    }
    if((config->print_format && !config->print) ||
            (config->print && (!pm_targets || config->noconfirm || config->quiet ||
             config->op_q_list || config->op_s_search || config->op_s_info))) {
        pm_fprintf(stderr, PM_LOG_ERROR, "invalid option\n");
        return(1);
    }
    if(config->op == PM_OP_SYNC) {
        if((config->flags & (PM_TRANS_FLAG_ALLDEPS | PM_TRANS_FLAG_ALLEXPLICIT)) &&
                (config->op_q_list || config->op_s_search || config->op_s_info)) {
            pm_fprintf(stderr, PM_LOG_ERROR, "invalid option: install reason requires an install or upgrade\n");
            return(1);
        }
        if((config->flags & PM_TRANS_FLAG_NEEDED) &&
                (config->op_q_list || config->op_s_search || config->op_s_info)) {
            pm_printf(PM_LOG_ERROR, "invalid option: --needed requires an offline install or upgrade\n");
            return(1);
        }
        if(config->op_q_list + config->op_s_search + config->op_s_info > 1) {
            pm_printf(PM_LOG_ERROR, "invalid option: select one offline query\n");
            return(1);
        }
        if(config->op_s_search) return(0);
        if(config->op_q_list) {
            if(!pm_targets) return(0);
            pm_printf(PM_LOG_ERROR, "invalid option: offline list takes no targets\n");
            return(1);
        }
        if(config->op_s_info && !pm_targets) {
            pm_printf(PM_LOG_ERROR, "invalid option: --info requires at least one package name\n");
            return(1);
        }
    }
    if(config->op == PM_OP_UPGRADE && config->print) {
        /* A path is a single field in each printed plan line. */
        for(alpm_list_t *t = pm_targets; t; t = alpm_list_next(t)) {
            const unsigned char *p = t->data;
            const unsigned char *start = p;
            while(*p >= 32 && *p != 127) ++p;
            if(p == start || *p) {
                pm_fprintf(stderr, PM_LOG_ERROR, "invalid archive path\n");
                return(1);
            }
        }
    }
    if(config->op == PM_OP_UPGRADE && alpm_list_count(pm_targets) > PM_REPO_LIMIT) {
        pm_fprintf(stderr, PM_LOG_ERROR, "invalid option: at most 8 local archives\n");
        return(1);
    }
    if(!config->op_s_info && !config->print && (!config->noconfirm || !pm_targets ||
            !*(char *)pm_targets->data)) {
        pm_fprintf(stderr, PM_LOG_ERROR, "%s\n", config->op == PM_OP_UPGRADE ?
                "invalid option: specify --noconfirm and 1 to 8 local archives" :
                "invalid option: specify --noconfirm and at least one package name");
        return(1);
    }
    if(config->op == PM_OP_SYNC || config->op == PM_OP_REMOVE || config->op == PM_OP_DATABASE) {
        if(config->op == PM_OP_SYNC && config->quiet) {
            pm_printf(PM_LOG_ERROR, "invalid option: --quiet requires --list or --search for offline sync\n");
            return(1);
        }
        for(alpm_list_t *i = pm_targets; i; i = alpm_list_next(i)) {
            const char *name = i->data;
            if(strlen(name) >= sizeof(((struct pm_archive *)0)->name) || !pm_valid_name(name)) {
                pm_fprintf(stderr, PM_LOG_ERROR, "invalid package name: %s\n", name);
                return(1);
            }
        }
    }
}""", (793, 794),
           # [options] DBPath is the only directive relevant to this port.
           # Reject Include, unknown keys and repositories instead of ignoring them.
           (961, 963), 'if(value && *value && strcmp(key, "DBPath") == 0) {',
           (1007, 1009), "if(!config->dbpath) return(1);", (1010, 1011),
           "} else {", "pm_printf(PM_LOG_ERROR,", (1039, 1040),
           "return(1);", "}", (1044, 1045),
           (1082, 1088), "(void)givendb;", (1090, 1102), (1108, 1127),
           "if(!section) { ret = 1; goto cleanup; }", (1128, 1135), 1137,
           r'pm_printf(PM_LOG_ERROR, "unsupported section [%s]\n", section);',
           (1142, 1143), (1145, 1170), (1212, 1214), 1235,
           "if(ferror(fp)) ret = 1;", (1237, 1241),
           "if(!ret) setlibpaths();", (1244, 1256),
           # main: single task, no signal handlers, downloads, stdin target
           # stream, or transaction logging.
           (1287, 1289), (1328, 1329),
           "if(!config || !config->configfile) return(EXIT_FAILURE);",
           (1336, 1344), (1351, 1364),
           r'''if(!config->rootdir && alpm_option_set_root(ROOTDIR) != 0) {
    pm_printf(PM_LOG_ERROR, "cannot set root: %s\n", alpm_strerrorlast());
    cleanup(EXIT_FAILURE);
}''',
           # Keep NOLOCK and warning suppression for print. Retain file
           # conflict checks so preview uses the normal prepare path.
           (1403, 1407), (1419, 1420),
           # Previews skip make_lock, which normally checks the root.
           r"""if(!pm_root_valid()) {
    pm_fprintf(stderr, PM_LOG_ERROR, "invalid transaction root\n");
    cleanup(EXIT_FAILURE);
}""",
           (1423, 1426), (1456, 1459),
           "if(ferror(stdout)) ret = EXIT_FAILURE;", (1460, 1462),
           "if(config->print && ferror(stdout)) ret = EXIT_FAILURE;", (1463, 1465),
           "if(config->print && ferror(stdout)) ret = EXIT_FAILURE;", (1466, 1468),
           "if(ferror(stdout)) ret = EXIT_FAILURE;", (1469, 1471),
           "if((config->print || config->op_q_list || config->op_s_search || config->op_s_info)"
           " && ferror(stdout)) ret = EXIT_FAILURE;",
           (1472, 1474),
           "if(ferror(stdout)) ret = EXIT_FAILURE;", (1475, 1484))
    return units
