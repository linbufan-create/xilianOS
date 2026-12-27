# SPDX-License-Identifier: GPL-3.0-only
"""Select pacman 3.5.4's local query frontend from the verified source tree.

Ranges are inclusive upstream line numbers, not a second implementation of
the CLI. Preserve copyright notices and map diagnostics back to the tarball.
Compile with src/pacman before lib/libalpm on the header search path.
"""
from hashlib import sha256
from pathlib import Path


# Refuse to apply a line selection to another version or a modified file.
HASHES = {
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
    # mbasename, strtrim and the normal (non-progress-bar) log path.
    select("util", (1, 23), (28, 32), 35, (44, 50), (184, 191), (298, 326),
           (997, 1021), (1075, 1121))
    select("callback", (1, 25), (32, 37), (690, 695), 703, 705)
    select("package", (1, 25), (31, 36), (232, 251))  # dump_pkg_files
    select("query", (1, 24), 26, (31, 38),
           # display: file list or name/version, including quiet forms.
           # A failed read of local/*/files is not an empty package.
           (460, 463), 472, "pm_errno = 0;", 473,
           "if(pm_errno == PM_ERR_DB_OPEN) return(1);", 474,
           # pacman_query: unfiltered local cache and named-target loops.
           (481, 499), (523, 524), 528, (534, 535), "{", (537, 551),
           (560, 562), 566, (568, 574), "{", (576, 582), (587, 594))

    select("pacman", (1, 31), (34, 35), (49, 62),
           # Restrict help to options actually compiled into this binary.
           r'''static void usage(int op, const char * const myname)
{
    (void)op;
    printf("usage: %s -Q [-ql] [-r ROOT] [-b PATH] [--config FILE] [PACKAGE ...]\n", myname);
    printf("  -Q --query    local database only\n"
           "  -q --quiet    -l --list     -b --dbpath PATH\n"
           "  -r --root ROOT    -h --help    -V --version\n");
}''',
           (221, 233), (281, 295),  # version, cleanup
           # Defer the default DBPath until both overrides have been parsed.
           (345, 363),
           'ret = snprintf(path, PATH_MAX, "%s%s", alpm_option_get_root(), &DBPATH[1]);',
           "if(ret < 0 || ret >= PATH_MAX) cleanup(EXIT_FAILURE);",
           (365, 366), "} else if(!config->dbpath) config->dbpath = strdup(DBPATH);",
           "if(!config->dbpath) cleanup(EXIT_FAILURE);",
           (376, 383), (397, 401),
           # parsearg_op, parsearg_global, parsearg_query and parseargs.
           (423, 426), (430, 432), (445, 463), (478, 479),
           "if(!*optarg || strlen(optarg) >= PATH_MAX) return(1);", (480, 483),
           "if(!config->configfile) return(1);", 484, (513, 514),
           "if(!*optarg || strlen(optarg) >= PATH_MAX) return(1);",
           "free(config->dbpath);", 515, "if(!config->dbpath) return(1);",
           516, "case 'r': check_optarg();",
           "if(!*optarg || strlen(optarg) >= PATH_MAX) return(1);",
           "free(config->rootdir); config->rootdir = strdup(optarg);",
           "if(!config->rootdir) return(1);", "break;",
           (519, 522), (534, 536), 543, 547, (551, 554),
           (644, 653), 'const char *optstring = "QVb:hlqr:";',
           (655, 656), 658, (663, 664), 673, 677, (683, 684), 695,
           (709, 753), (757, 759), (770, 794),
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
           # stream, transaction logging or operations which modify packages.
           (1287, 1289), (1328, 1329),
           "if(!config || !config->configfile) return(EXIT_FAILURE);",
           (1336, 1344), (1351, 1364),
           r'''if(!config->rootdir && alpm_option_set_root(ROOTDIR) != 0) {
    pm_printf(PM_LOG_ERROR, "cannot set root: %s\n", alpm_strerrorlast());
    cleanup(EXIT_FAILURE);
}''',
           (1403, 1407), (1456, 1457), (1467, 1468),
           "if(ferror(stdout)) ret = EXIT_FAILURE;", 1469, (1476, 1484))
    return units
