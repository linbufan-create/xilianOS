# SPDX-License-Identifier: GPL-3.0-only
"""Read a small declarative subset of build files. Never execute project code."""
from dataclasses import dataclass
import re

BUILD_FILES = {"Makefile", "makefile", "GNUmakefile", "CMakeLists.txt", "Makefile.am"}
TOOLS = {"make", "cmake", "automake", "autoconf", "gcc"}
VAR = re.compile(r"\$\(([A-Za-z_]\w*)\)|\$\{([A-Za-z_]\w*)\}", re.ASCII)
IDENT = re.compile(r"[A-Za-z_]\w*(?:=[-+a-zA-Z0-9._]+)?", re.ASCII)


@dataclass
class Target:
    system: str
    units: list[str]
    includes: list[str]
    defines: list[str]
    links: list[str]
    config: str | None = None


def expand(value, variables):
    for _ in range(12):
        if len(value) > 8192:
            raise ValueError("build expression too large")
        if "$" not in value:
            return value

        def replace(match):
            key = match[1] or match[2]
            if key not in variables:
                raise ValueError(f"unknown build variable: {key}")
            return variables[key]

        # Bound expansion before concatenating repeated references.
        if value.count("$") > 64:
            raise ValueError("too many build variable references")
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


def make_target(text, name, library, automake, files):
    variables, rules = {}, {}
    for line in text.replace("\\\n", " ").splitlines():
        if line.startswith("\t"):
            continue  # Never interpret recipes, including compiler commands.
        line = line.partition("#")[0].strip()
        if not line:
            continue
        assignment = re.fullmatch(r"([\w.-]+)\s*([+?:]?=)\s*(.*)", line)
        if assignment:
            key, op, value = assignment.groups()
            if op == "+=":
                value = variables.get(key, "") + " " + value
            if op != "?=" or key not in variables:
                if len(value) > 8192:
                    raise ValueError("Make variable too long")
                variables[key] = value.strip()
        elif ":" in line and not automake:
            target, prereqs = line.split(":", 1)
            for t in expand(target, variables).split():
                rules.setdefault(t, []).append(prereqs.strip())
        else:
            raise ValueError("unsupported Make directive or conditional")

    def words(key):
        return expand(variables.get(key, ""), variables).split()

    flags = words("CPPFLAGS") + words("CFLAGS") + words("LDLIBS") + words("LDFLAGS")
    if automake:
        targets = words("lib_LIBRARIES" if library else "bin_PROGRAMS")
        if len(targets) != 1:
            raise ValueError("expected one Automake program or static library")
        prefix = re.sub(r"\W", "_", targets[0])
        sources = words(prefix + "_SOURCES")
        for var in ("AM_CPPFLAGS", "AM_CFLAGS", prefix + "_CPPFLAGS", prefix + "_CFLAGS",
                    prefix + "_LDADD", prefix + "_LDFLAGS"):
            flags += words(var)
    else:
        options = [name] if not library else [name + ".a", "lib" + name + ".a"]
        possible = [t for t in options if t in rules]
        if not possible and "all" in rules:
            possible = expand(" ".join(rules["all"]), variables).split()
        if len(possible) != 1:
            raise ValueError("no unambiguous Make target")
        target = possible[0]
        sources = expand(" ".join(rules.get(target, [])), variables).split()
        if not sources and target + ".c" in files and not library:
            sources = [target + ".c"]
        selected = []
        for src in sources:
            if src.endswith(".o"):
                deps = expand(" ".join(rules.get(src, [])), variables).split()
                candidates = [p for p in deps if p.endswith(".c")]
                if len(candidates) > 1 or any(not p.endswith((".c", ".h")) for p in deps):
                    raise ValueError(f"unsupported object rule: {src}")
                src = candidates[0] if candidates else src[:-2] + ".c"
            selected.append(src)
        sources = selected
    inc, defs, libs = [], [], []
    for flag in flags:
        if flag.startswith("-D"):
            defs.append(flag[2:])
        elif flag.startswith("-I"):
            inc.append(flag[2:])
        elif flag.startswith("-l"):
            libs.append(flag[2:])
        elif not re.fullmatch(r"-(?:W[\w=-]*|O[0-3sz]?|g|pedantic|std=(?:gnu|c)(?:89|90|99|11))", flag):
            raise ValueError(f"unsupported Make flag: {flag!r}")
    return Target("automake" if automake else "make", sources, inc, defs, libs)


def cmake_target(text, name, library):
    variables = {"CMAKE_CURRENT_SOURCE_DIR": ".", "CMAKE_SOURCE_DIR": "."}
    targets, settings = {}, []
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
        if op not in ("project", "set", "add_executable", "add_library", "target_include_directories",
                      "target_compile_definitions", "target_link_libraries"):
            raise ValueError(f"unsupported CMake directive: {op}")
        values = expand(call[2], variables).replace(";", " ").split()
        if not values or any('"' in s[1:-1] or s.startswith('"') != s.endswith('"') for s in values):
            raise ValueError(f"unsupported CMake arguments: {op}")
        key, *args = [s.strip('"') for s in values]
        if op == "project":
            variables["PROJECT_NAME"] = key
        elif op == "set":
            if key.startswith("CMAKE_") or "CACHE" in args or "PARENT_SCOPE" in args:
                raise ValueError("unsupported CMake environment change")
            variables[key] = " ".join(args)
        elif op in ("add_executable", "add_library"):
            if key in targets:
                raise ValueError("duplicate CMake target")
            targets[key] = (op, args)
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
    result = Target("cmake", sources, [], [], [])
    for op, target, values in settings:
        if target not in targets:
            raise ValueError(f"unknown CMake target: {target}")
        if key == target:
            dest = {"target_include_directories": result.includes,
                    "target_compile_definitions": result.defines,
                    "target_link_libraries": result.links}[op]
            dest.extend(v for v in values if v not in ("PUBLIC", "PRIVATE", "INTERFACE"))
    return result


def config_header(content, files):
    """Recognize a minimal config.h template without invoking M4 or configure."""
    if len(content) > 65536:
        raise ValueError("configure.ac too large")
    header = []
    configured = False
    for line in content.decode("utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or line in ("AC_OUTPUT", "AC_PROG_CC"):
            continue
        if line == "AC_FUNC_ALLOCA":
            header += ["#define HAVE_ALLOCA 1", "#define alloca __builtin_alloca"]
            continue
        call = re.fullmatch(r"(\w+)\(([^()]*)\)", line, re.ASCII)
        if not call:
            raise ValueError("unsupported configure.ac expression")
        op, value = call.groups()
        if op in ("AC_PREREQ", "AM_INIT_AUTOMAKE"):
            continue
        if op == "AC_INIT":
            init = re.fullmatch(r"\[([\w.+-]+)\],\s*\[([\w.+-]+)\](?:,.*)?", value, re.ASCII)
            if not init:
                raise ValueError("expected literal package and version")
            header.extend([f'#define PACKAGE_NAME "{init[1]}"', f'#define PACKAGE_VERSION "{init[2]}"',
                           f'#define PACKAGE "{init[1]}"', f'#define VERSION "{init[2]}"'])
        elif op == "AC_CONFIG_SRCDIR" and value.strip("[]") in files:
            continue
        elif op == "AC_CONFIG_HEADERS" and value == "[config.h]":
            configured = True
        elif op == "AC_CONFIG_FILES" and value == "[Makefile]":
            continue
        elif op == "AC_CHECK_HEADERS" and re.fullmatch(r"\[[\w. ]+\]", value):
            for path in value[1:-1].split():
                if path not in {"stdio.h", "stdlib.h", "string.h", "ctype.h", "unistd.h", "errno.h",
                                "stdint.h", "stddef.h", "stdarg.h", "stdbool.h", "inttypes.h"}:
                    raise ValueError(f"unsupported header probe: {path}")
                header.append("#define HAVE_" + path.upper().replace(".", "_") + " 1")
        else:
            raise ValueError(f"unsupported autoconf check: {op}")
    return "\n".join(header) + "\n" if configured else None


def select(files, name, library=False):
    build_files = BUILD_FILES.intersection(files)
    if len(build_files) > 1:
        raise ValueError("ambiguous build systems")
    if build_files:
        file = next(iter(build_files))
        if len(files[file]) > 65536:
            raise ValueError("build file too large")
        text = files[file].decode("utf-8").replace("\r\n", "\n")
        target = (cmake_target(text, name, library) if file == "CMakeLists.txt" else
                  make_target(text, name, library, file == "Makefile.am", files))
    else:
        units = sorted(p for p in files if p.endswith(".c"))
        if any("/" in p and not re.fullmatch(r"src/[^/]+\.c", p) for p in units):
            raise ValueError("nested C sources need a build file")
        target = Target("direct", units, [], [], [])
    if "configure.ac" in files:
        if target.system != "automake":
            raise ValueError("configure.ac requires a supported Makefile.am")
        target.config = config_header(files["configure.ac"], files)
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
