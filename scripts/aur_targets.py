# SPDX-License-Identifier: GPL-3.0-only
"""Read a small declarative subset of build files. Never execute project code."""
from dataclasses import dataclass
import re

BUILD_FILES = {"Makefile", "makefile", "GNUmakefile", "CMakeLists.txt", "Makefile.am", "Makefile.in"}
TOOLS = {"make", "cmake", "automake", "autoconf", "gcc"}
VAR = re.compile(r"\$\(([A-Za-z_]\w*)\)|\$\{([A-Za-z_]\w*)\}", re.ASCII)
MAKE_OBJECTS = re.compile(r"\$\(([A-Za-z_]\w*):\.c=\.o\)|\$\{([A-Za-z_]\w*):\.c=\.o\}", re.ASCII)
# Inside wildcard, allow literal paths and simple variable references only.
PATTERNS = r"(?:[^$(){}]|\$\([A-Za-z_]\w*\)|\$\{[A-Za-z_]\w*\})+"
MAKE_WILDCARD = re.compile(rf"\$\(wildcard[ \t]({PATTERNS})\)|\$\{{wildcard[ \t]({PATTERNS})\}}", re.ASCII)
IDENT = re.compile(r"[A-Za-z_]\w*(?:=[-+a-zA-Z0-9._]+)?", re.ASCII)


@dataclass
class Target:
    system: str
    units: list[str]
    includes: list[str]
    defines: list[str]
    links: list[str]
    config: str | None = None


def expand(value, variables, *, make_files=None, object_lists=True, rounds=12):
    objects = {}
    for remaining in reversed(range(rounds)):
        if len(value) > 8192:
            raise ValueError("build expression too large")
        if "$" not in value:
            return value

        def replace(match):
            key = match[1] or match[2]
            if variables.get(key) is None:
                raise ValueError(f"unknown build variable: {key}")
            return variables[key]

        def object_list(match):
            key = match[1] or match[2]
            if key not in objects:
                # Source lists may use wildcard, but not nested object transforms.
                sources = expand(replace(match), variables, make_files=make_files,
                                 object_lists=False, rounds=remaining)
                objects[key] = " ".join(word[:-2] + ".o" if word.endswith(".c") else word
                                        for word in sources.split())
            return objects[key]

        # Bound expansion before concatenating repeated references.
        if value.count("$") > 64:
            raise ValueError("too many build variable references")
        if make_files is not None:
            def wildcard(match):
                patterns = expand(match[1] or match[2], variables, rounds=remaining)
                return make_glob(patterns.split(), make_files)

            value = MAKE_WILDCARD.sub(wildcard, value)
            if object_lists:
                value = MAKE_OBJECTS.sub(object_list, value)
            if "$" in VAR.sub("", value):
                raise ValueError("unsupported Make expression")
        value = VAR.sub(replace, value)
    raise ValueError("dynamic or cyclic build expression")


def relative(path):
    path = path.removeprefix("./").rstrip("/") if path != "./" else "."
    if path == ".":
        return path
    if not path or any(not re.fullmatch(r"[\w.+-]+", part, re.ASCII) or part in (".", "..")
                       for part in path.split("/")):
        raise ValueError(f"unsupported build path: {path!r}")
    return path


def glob_selector(pattern):
    directory, slash, mask = pattern.rpartition("/")
    if mask not in ("*.c", "*.h") or directory.endswith("/"):
        raise ValueError(f"unsupported source pattern: {pattern!r}")
    directory = relative(directory) if slash else "."
    return ("" if directory == "." else directory, mask[1:])


def make_glob(patterns, files):
    # GNU Make sorts each group independently, in pattern order.
    groups = {}
    for path in sorted(files):
        directory, _, name = path.rpartition("/")
        if not name.startswith("."):
            groups.setdefault((directory, name[-2:]), []).append(path)
    result = []
    size = 0
    for pattern in patterns:
        for path in groups.get(glob_selector(pattern), ()):
            size += len(path) + bool(result)
            if size > 8192:
                raise ValueError("Make wildcard result too large")
            result.append(path)
    if not result:
        # Never let an unmatched explicit list trigger implicit NAME.c.
        raise ValueError("no matching Make wildcard sources")
    return " ".join(result)


def make_target(text, name, library, automake, files):
    variables, rules = {}, {}
    simple = set()

    def rule_name(path):
        # Make merges ./ aliases before it decides whether to infer NAME.c.
        # Keep the rest of the snapshot path intact, including its case.
        return re.sub(r"^(?:\./)+", "", path)

    def immediate(value):
        # An unselected rule may use unsupported syntax. Keep it unresolved
        # instead of letting later assignments change what it refers to.
        try:
            return expand(value, variables, make_files=files)
        except ValueError:
            return None

    def assign(table, key, value, append):
        if append and key in table:
            old = table[key]
            value = None if old is None or value is None else old + " " + value
        if value is not None:
            if len(value) > 8192:
                raise ValueError("Make expression too long")
            value = value.strip()
        table[key] = value

    for line in text.replace("\\\n", " ").splitlines():
        if line.startswith("\t"):
            continue  # Never interpret recipes, including compiler commands.
        line = line.partition("#")[0].strip()
        if not line:
            continue
        assignment = re.fullmatch(r"([\w.-]+)\s*([+?:]?=)\s*(.*)", line)
        if assignment:
            key, op, value = assignment.groups()
            if op == "?=" and key in variables:
                continue
            if op == ":=":
                simple.add(key)
            elif op != "+=":
                simple.discard(key)
            # += inherits the existing flavor. Expand before replacing the
            # old value so FLAGS := $(FLAGS) -DNEW reads the previous FLAGS.
            if key in simple:
                value = immediate(value)
            assign(variables, key, value, op == "+=")
        elif ":" in line and not automake:
            # A substitution in a target list can precede the rule separator.
            separator = MAKE_OBJECTS.sub(lambda m: " " * len(m[0]), line).find(":")
            if separator < 0:
                raise ValueError("missing Make rule separator")
            target, prereqs = line[:separator], line[separator + 1:]
            deps = immediate(prereqs.strip())
            for t in expand(target, variables, make_files=files).split():
                assign(rules, rule_name(t), deps, True)
        else:
            raise ValueError("unsupported Make directive or conditional")

    def words(key, table=variables):
        value = table.get(key, "")
        if value is None:
            raise ValueError(f"unresolved Make expression: {key}")
        return expand(value, variables, make_files=files).split()

    def flag_words(key):
        # Resolve operands within this variable only. A trailing -I must
        # never consume the next variable's first token or another option.
        args = iter(words(key))
        for flag in args:
            if flag in ("-I", "-D", "-l"):
                value = next(args, "")
                if not value or value.startswith("-"):
                    raise ValueError(f"missing operand for {flag} in {key}")
                flag += value
            yield flag

    flags = [flag for key in ("CPPFLAGS", "CFLAGS", "LDLIBS", "LDFLAGS") for flag in flag_words(key)]
    options = [name] if not library else [name + ".a", "lib" + name + ".a"]
    if automake:
        targets = words("lib_LIBRARIES" if library else "bin_PROGRAMS")
        # A sole target may differ from the package name. Among several,
        # match the original spelling before deriving Automake variable names.
        if len(targets) > 1 and any(not re.fullmatch(r"[\w+][\w.+-]*", t, re.ASCII)
                                    or (library and not t.endswith(".a")) for t in targets):
            raise ValueError("expected plain Automake target names")
        matches = targets if len(targets) == 1 else [t for t in targets if t in options]
        if len(matches) != 1:
            raise ValueError("no unambiguous Automake target")
        prefix = re.sub(r"\W", "_", matches[0])
        if sum(re.sub(r"\W", "_", t) == prefix for t in targets) != 1:
            raise ValueError("ambiguous Automake variable prefix")
        sources = words(prefix + "_SOURCES")
        if len(targets) > 1 and not sources:
            raise ValueError("expected explicit sources for selected Automake target")
        for var in ("AM_CPPFLAGS", "AM_CFLAGS", prefix + "_CPPFLAGS", prefix + "_CFLAGS",
                    prefix + "_LDADD", prefix + "_LDFLAGS"):
            flags.extend(flag_words(var))
    else:
        possible = [t for t in options if t in rules]
        if not possible and "all" in rules:
            possible = words("all", rules)
        if len(possible) != 1 or possible[0].endswith("/"):
            raise ValueError("no unambiguous Make target")
        target = relative(rule_name(possible[0]))
        sources = words(target, rules)
        if not sources and target + ".c" in files and not library:
            sources = [target + ".c"]
        selected = []
        for src in sources:
            if src.endswith(".o"):
                src = relative(rule_name(src))
                deps = words(src, rules)
                # A separate dependency rule can repeat the same source.
                candidates = {relative(rule_name(p)) for p in deps if p.endswith(".c")}
                if len(candidates) > 1 or any(not p.endswith((".c", ".h")) for p in deps):
                    raise ValueError(f"unsupported object rule: {src}")
                src = next(iter(candidates), src[:-2] + ".c")
            selected.append(src)
        sources = selected
    inc, defs, libs = [], [], []
    for flag in flags:
        if flag.startswith("-D"):
            defs.append(flag[2:])
        elif flag.startswith("-I"):
            inc.append(flag[2:])
        elif flag.startswith("-l"):
            lib = flag[2:]
            if lib in (".", "..") or not re.fullmatch(r"[\w.+][\w.+-]*", lib, re.ASCII):
                raise ValueError(f"unsupported Make library: {lib!r}")
            libs.append(lib)
        elif not re.fullmatch(r"-(?:W[\w=-]*|O[0-3sz]?|g|pedantic|std=(?:gnu|c)(?:89|90|99|11))", flag):
            raise ValueError(f"unsupported Make flag: {flag!r}")
    return Target("automake" if automake else "make", sources, inc, defs, libs)


def cmake_glob(patterns, files):
    # A snapshot is immutable. CONFIGURE_DEPENDS needs no filesystem watcher.
    if patterns[:1] == ["CONFIGURE_DEPENDS"]:
        patterns = patterns[1:]
    if not patterns:
        raise ValueError("expected CMake source patterns")
    selectors = {glob_selector(pattern) for pattern in patterns}
    # Select exact parent directories from verified input names only.
    names = sorted(p for p in files if (p.rpartition("/")[0], p[-2:]) in selectors)
    result = " ".join(names)
    if len(result) > 8192:
        raise ValueError("CMake glob result too large")
    return result


def cmake_project_version(variables, name, args):
    version = ""
    if "VERSION" in args:
        keywords = {"VERSION", "LANGUAGES", "DESCRIPTION", "HOMEPAGE_URL"}
        tail = args[args.index("VERSION") + 1:]
        if (args[0] not in keywords or args.count("VERSION") != 1 or not tail or
                not re.fullmatch(r"[0-9]+(?:\.[0-9]+){0,3}", tail[0]) or
                (len(tail) > 1 and tail[1] not in keywords)):
            raise ValueError("unsupported CMake project version")
        version = tail[0]
    # Preserve leading zeros. Missing components clear previous values.
    parts = version.split(".")
    for prefix in ("PROJECT_VERSION", "CMAKE_PROJECT_VERSION", name + "_VERSION"):
        variables[prefix] = version
        for i, component in enumerate(("MAJOR", "MINOR", "PATCH", "TWEAK")):
            variables[prefix + "_" + component] = parts[i] if i < len(parts) else ""


def cmake_target(text, name, library, files):
    variables = {"CMAKE_CURRENT_SOURCE_DIR": ".", "CMAKE_SOURCE_DIR": "."}
    targets, settings = {}, []
    option_defs = {}
    generated_docs, global_defs, global_includes = set(), [], []
    text = re.sub(r"#[^\n]*", "", text)
    pos = 0
    statement = re.compile(r"\s*(\w+)\s*\(([^()]*)\)", re.ASCII)
    text = text.rstrip()
    while pos < len(text):
        call = statement.match(text, pos)
        if not call:
            raise ValueError("unsupported CMake syntax")
        pos = call.end()
        op = call[1].lower()
        if op in ("cmake_minimum_required", "install", "enable_testing"):
            continue
        # Documentation-only edges never enter the C target graph. In
        # particular, neither a docs command nor its redirection is run.
        if op == "add_custom_command":
            match = re.fullmatch(r'\s*OUTPUT\s+([a-zA-Z0-9_.+-]+\.[1-9]\.gz)\s+'
                                 r'COMMAND\s+gzip\s+-c\s+-9\s+'
                                 r'(?:\$\{CMAKE_SOURCE_DIR}/)?([a-zA-Z0-9_.+-]+\.[1-9])\s+'
                                 r'>{1,2}\s+(?:\$\{CMAKE_CURRENT_BINARY_DIR}/)?\1\s+'
                                 r'DEPENDS\s+(?:\$\{CMAKE_SOURCE_DIR}/)?\2'
                                 r'(?:\s+COMMENT\s+"[^"$]*")?\s*', call[2])
            if not match or match[1] != match[2] + ".gz":
                raise ValueError("unsupported custom CMake output")
            generated_docs.add(match[1])
            continue
        if op == "add_custom_target":
            match = re.fullmatch(r"\s*[\w.-]+\s+(?:ALL\s+)?DEPENDS\s+(\S+)\s*", call[2])
            if not match or match[1] not in generated_docs:
                raise ValueError("unsupported custom CMake target")
            continue
        if op not in ("file", "include_directories", "add_compile_definitions", "add_definitions",
                      "target_sources", "target_compile_features", "target_compile_options",
                      "project", "set", "list", "add_executable", "add_library", "target_include_directories",
                      "target_compile_definitions", "target_link_libraries"):
            raise ValueError(f"unsupported CMake directive: {op}")
        values = expand(call[2], variables).replace(";", " ").split()
        if not values or any('"' in s[1:-1] or s.startswith('"') != s.endswith('"') for s in values):
            raise ValueError(f"unsupported CMake arguments: {op}")
        key, *args = [s.strip('"') for s in values]
        if op == "project":
            # This parser accepts one source tree, with no add_subdirectory.
            # Keep paths relative to the snapshot, never to the host checkout.
            variables["PROJECT_NAME"] = key
            variables["CMAKE_PROJECT_NAME"] = key
            variables["PROJECT_SOURCE_DIR"] = "."
            variables[key + "_SOURCE_DIR"] = "."
            cmake_project_version(variables, key, args)
        elif op == "set":
            if key == "CMAKE_C_STANDARD" and args in (["90"], ["99"], ["11"]):
                continue
            if key.startswith("CMAKE_") or "CACHE" in args or "PARENT_SCOPE" in args:
                raise ValueError("unsupported CMake environment change")
            variables[key] = " ".join(args)
        elif op == "file":
            # Only a literal GLOB and a literal destination are supported.
            declaration = re.match(r"\s*GLOB\s+([A-Za-z_]\w*)\s+", call[2], re.ASCII)
            if not declaration or declaration[1].startswith("CMAKE_"):
                raise ValueError("unsupported CMake file operation")
            variables[declaration[1]] = cmake_glob(args[1:], files)
        elif op == "list":
            # Only list elements may use variables. Keep the operation and
            # destination literal, and snapshot expanded elements at this call.
            declaration = re.match(r"\s*(?:APPEND|PREPEND)\s+[A-Za-z_]\w*\s+", call[2], re.ASCII)
            if not declaration or len(args) < 2:
                raise ValueError("unsupported CMake list operation")
            var, *items = args
            if var.startswith("CMAKE_") or "CACHE" in items or "PARENT_SCOPE" in items:
                raise ValueError("unsupported CMake environment change")
            old = variables.get(var, "")
            new = " ".join(items)
            merged = (old + " " + new if key == "APPEND" else new + " " + old).strip()
            if len(merged) > 8192:
                raise ValueError("CMake list too large")
            variables[var] = merged
        elif op == "include_directories":
            global_includes.extend([key, *args])
        elif op == "add_compile_definitions":
            global_defs.extend(d.removeprefix("-D") for d in [key, *args])
        elif op == "add_definitions":
            if not all(d.startswith("-D") for d in [key, *args]):
                raise ValueError("expected -D definitions")
            global_defs.extend(d[2:] for d in [key, *args])
        elif op in ("add_executable", "add_library"):
            if key in targets:
                raise ValueError("duplicate CMake target")
            targets[key] = (op, args)
        elif op == "target_compile_options":
            if key not in targets:
                raise ValueError(f"unknown CMake target: {key}")
            kind, sources = targets[key]
            if kind == "add_library" and sources[:1] == ["INTERFACE"]:
                raise ValueError("interface libraries cannot take private compile options")
            if len(args) < 2 or args[0] != "PRIVATE":
                raise ValueError("expected private CMake compile options")
            # Never forward raw flags. Keep the toolchain's diagnostic policy.
            for flag in args[1:]:
                if flag.startswith("-D") and len(flag) > 2:
                    option_defs.setdefault(key, []).append(flag[2:])
                elif flag not in ("-Wall", "-Wextra", "-Wpedantic", "-pedantic"):
                    raise ValueError(f"unsupported CMake compile option: {flag}")
        else:
            settings.append((op, key, args))
    kind = "add_library" if library else "add_executable"
    choices = [k for k, (op, _) in targets.items() if op == kind]
    matches = [k for k in choices if k == name or (library and name == "lib" + k)]
    if len(matches or choices) != 1:
        raise ValueError("no unambiguous CMake target")
    key = (matches or choices)[0]
    sources = targets[key][1]
    if library and sources[:1] in (["STATIC"], ["INTERFACE"]):
        sources = sources[1:]
    result = Target("cmake", sources, global_includes, global_defs, [])
    for op, target, values in settings:
        if target not in targets:
            raise ValueError(f"unknown CMake target: {target}")
        if key == target:
            values = [v for v in values if v not in ("PUBLIC", "PRIVATE", "INTERFACE")]
            if op == "target_compile_definitions":
                # Strip after scope parsing so -DPRIVATE still defines a macro.
                values = [v.removeprefix("-D") for v in values]
            if op == "target_compile_features":
                if not set(values) <= {"c_std_90", "c_std_99", "c_std_11"}:
                    raise ValueError("unsupported target language features")
                continue
            dest = {"target_sources": result.units, "target_include_directories": result.includes,
                    "target_compile_definitions": result.defines,
                    "target_link_libraries": result.links}[op]
            dest.extend(values)
    # Options follow ordinary definitions. Keep the first copy of each flag.
    result.defines.extend(dict.fromkeys(option_defs.get(key, ())))
    return result


# Fixed i386 ABI and features actually available via the auto profile.
HEADERS = {"stdio.h", "stdlib.h", "string.h", "ctype.h", "unistd.h", "errno.h",
           "stdint.h", "stddef.h", "stdarg.h", "stdbool.h", "inttypes.h", "time.h",
           "sys/stat.h", "sys/time.h", "sys/types.h", "fcntl.h", "getopt.h", "err.h",
           "sys/mman.h", "dirent.h", "sys/ioctl.h"}
FUNCTIONS = {"getopt", "strdup", "strndup", "strtok_r", "strtol", "strtoul", "strerror",
             "memchr", "memmove", "strnlen", "getenv", "gmtime_r", "localtime_r", "snprintf",
             "random", "srandom", "dup", "dup2", "dup3", "pread", "pwrite", "mmap", "mremap",
             "munmap", "getpagesize"}
INTEGER_SIZES = {"char": 1, "short": 2, "int": 4, "long": 4, "long long": 8}
SIZES = {prefix + name: size for prefix in ("", "signed ", "unsigned ")
         for name, size in INTEGER_SIZES.items()}
SIZES.update({"void *": 4, "void*": 4, "char *": 4, "char*": 4,
              "size_t": 4, "off_t": 4, "time_t": 4})


def configure(content, files):
    """Parse literal Autoconf declarations without invoking M4 or a shell."""
    if len(content) > 65536:
        raise ValueError("Autoconf input too large")
    header, variables = [], {}
    substitutions = {"CFLAGS": "", "CPPFLAGS": "", "LDFLAGS": "", "LIBS": ""}
    configured = False
    lines = iter(content.decode("utf-8").splitlines())
    for line in lines:
        line = line.strip()
        if not line or line.startswith(("#", "dnl ")) or line in (
                "AC_OUTPUT", "AC_PROG_CC", "AC_PROG_INSTALL", "dnl"):
            continue
        if line == "AC_HEADER_STDC":
            header.append("#define STDC_HEADERS 1")
            continue
        if line == "AC_FUNC_ALLOCA":
            header += ["#define HAVE_ALLOCA 1", "#define alloca __builtin_alloca"]
            continue
        assignment = re.fullmatch(r"([A-Za-z_]\w*)=([\w.+-]+)", line, re.ASCII)
        if assignment:
            if len(assignment[2]) > 96:
                raise ValueError("Autoconf literal too long")
            variables[assignment[1]] = assignment[2]
            continue
        if line.startswith(("AC_CHECK_HEADERS(", "AC_CHECK_FUNCS(")):
            # Only literal probe lists can span lines. Keep every token for
            # validation, including comments or directives inside the list.
            parts = [line]
            while ")" not in parts[-1]:
                continuation = next(lines, None)
                if continuation is None:
                    raise ValueError("unterminated Autoconf probe list")
                parts.append(continuation.strip())
            line = " ".join(parts)
        call = re.fullmatch(r"(\w+)\(([^()]*)\)", line, re.ASCII)
        if not call:
            raise ValueError("unsupported Autoconf expression")
        op, value = call.groups()
        if op in ("AC_CHECK_HEADERS", "AC_CHECK_FUNCS", "AC_CHECK_SIZEOF"):
            value = value.strip(" \t")
        plain = value[1:-1] if value.startswith("[") and value.endswith("]") else value
        if op in ("AC_PREREQ", "AM_INIT_AUTOMAKE", "AC_PREFIX_DEFAULT"):
            continue
        if op == "AC_INIT":
            if plain in files and plain.endswith(".c"):
                continue
            init = re.fullmatch(r"\[([\w.+-]+)\],\s*\[([\w.+-]+)\](?:,.*)?", value, re.ASCII)
            if not init:
                raise ValueError("expected literal package and version")
            if max(len(init[1]), len(init[2])) > 96:
                raise ValueError("Autoconf metadata too long")
            for key, literal in (("PACKAGE", init[1]), ("VERSION", init[2]),
                                 ("PACKAGE_NAME", init[1]), ("PACKAGE_VERSION", init[2])):
                header.append(f'#define {key} "{literal}"')
                substitutions[key] = literal
        elif op == "AC_CONFIG_SRCDIR" and plain in files:
            continue
        elif op in ("AC_CONFIG_HEADERS", "AC_CONFIG_HEADER") and plain == "config.h":
            configured = True
        elif op in ("AC_CONFIG_FILES", "AC_OUTPUT") and plain == "Makefile":
            continue
        elif op == "AC_SUBST" and plain in variables and plain not in substitutions:
            substitutions[plain] = variables[plain]
        elif op == "AC_DEFINE_UNQUOTED":
            definition = re.fullmatch(r'([A-Za-z_]\w*),\s*"\$([A-Za-z_]\w*)"', value, re.ASCII)
            if not definition or definition[2] not in variables or definition[1].startswith(("XOS_", "XLC_")):
                raise ValueError("unsupported Autoconf variable definition")
            header.append(f'#define {definition[1]} "{variables[definition[2]]}"')
        elif op == "AC_CHECK_SIZEOF":
            size = SIZES.get(plain)
            if size is None:
                raise ValueError("unsupported size probe")
            # Match Autoconf AS_TR_CPP for spaces and pointer stars.
            key = plain.upper().replace(" ", "_").replace("*", "P")
            header.append(f"#define SIZEOF_{key} {size}")
        elif op in ("AC_CHECK_HEADERS", "AC_CHECK_FUNCS"):
            if not plain.strip() or not re.fullmatch(r"[\w./ \t]+", plain, re.ASCII):
                raise ValueError("expected a literal Autoconf probe list")
            known = HEADERS if op == "AC_CHECK_HEADERS" else FUNCTIONS
            for symbol in plain.split():
                if symbol == "strings.h" and op == "AC_CHECK_HEADERS":
                    continue  # optional header absent in this profile
                if symbol not in known:
                    raise ValueError(f"unsupported {op} probe: {symbol}")
                key = re.sub("[^A-Z0-9]", "_", symbol.upper())
                header.append(f"#define HAVE_{key} 1")
        else:
            raise ValueError(f"unsupported Autoconf check: {op}")
    return ("\n".join(header) + "\n" if configured else None), substitutions


def select(files, name, library=False, *, makedepends=()):
    build_files = BUILD_FILES.intersection(files)
    if len(build_files) > 1:
        raise ValueError("ambiguous build systems")
    configs = {"configure.ac", "configure.in"}.intersection(files)
    if len(configs) > 1:
        raise ValueError("ambiguous Autoconf inputs")
    config, substitutions = None, {}
    if configs:
        if not build_files.intersection({"Makefile.in", "Makefile.am"}):
            raise ValueError("Autoconf requires a Makefile template")
        config, substitutions = configure(files[next(iter(configs))], files)
    if build_files:
        file = next(iter(build_files))
        if len(files[file]) > 65536:
            raise ValueError("build file too large")
        text = files[file].decode("utf-8").replace("\r\n", "\n")
        if file == "Makefile.in":
            if not configs:
                raise ValueError("missing Autoconf declarations")
            text = re.sub(r"@([A-Za-z_]\w*)@", lambda m: substitutions.get(m[1], m[0]), text)
            if len(text) > 65536:
                raise ValueError("expanded Makefile too large")
        target = (cmake_target(text, name, library, files) if file == "CMakeLists.txt" else
                  make_target(text, name, library, file == "Makefile.am", files))
        target.config = config
        if file == "Makefile.in":
            target.system = "autoconf"
    else:
        # Direct C snapshots may declare gcc as their only build tool.
        if set(makedepends) - {"gcc"}:
            raise ValueError(f"{name}: missing supported build file for declared build tools")
        units = sorted(p for p in files if p.endswith(".c"))
        if any("/" in p and not re.fullmatch(r"src/[^/]+\.c", p) for p in units):
            raise ValueError("nested C sources need a build file")
        target = Target("direct", units, [], [], [])
    units = []
    for src in target.units:
        path = relative(src)
        if path not in files or not path.endswith((".c", ".h")):
            raise ValueError(f"missing or unsupported build input: {path}")
        if path.endswith(".c") and path not in units:
            units.append(path)
    if len(units) > 24 or (not units and not (library and any(p.endswith(".h") for p in files))):
        raise ValueError("expected 1-24 C units or a header-only dependency")
    target.units = units
    target.includes = [relative(p) for p in target.includes]
    if len(target.includes) + len(target.defines) + len(target.links) > 64:
        raise ValueError("too many build settings")
    if any(not IDENT.fullmatch(d) or d.startswith(("XOS_", "XLC_")) for d in target.defines):
        raise ValueError("unsupported compile definition")
    return target
