# SPDX-License-Identifier: GPL-3.0-only
"""Offline build target selection, transitive source dependencies and guest test."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import aur_auto as auto
import aur_targets as targets
import xaur


def snapshot(directory, name, content, deps=(), tools=(), licenses=("MIT",)):
    directory.mkdir(parents=True)
    lines = [f"pkgbase = {name}", f"pkgname = {name}", "pkgver = 2.10", "pkgrel = 1",
             "arch = any", "pkgdesc = Fixture"]
    lines.extend("license = " + label for label in licenses)
    lines.extend("depends = " + d for d in deps)
    lines.extend("makedepends = " + d for d in tools)
    for path, source in content.items():
        data = source.encode("ascii")
        (directory / path).write_bytes(data)
        lines.extend(["source = " + path, "sha256sums = " + sha256(data).hexdigest()])
    (directory / ".SRCINFO").write_bytes(("\n".join(lines) + "\n").encode("ascii"))


def tree(root):
    snapshot(root / "depcheck", "depcheck", {
        "CMakeLists.txt": "project(depcheck VERSION 2.4 LANGUAGES C)\n"
                          "set(ENTRY ${PROJECT_SOURCE_DIR}/main.c)\n"
                          "list(APPEND UNITS ${ENTRY})\nadd_executable(${CMAKE_PROJECT_NAME} ${UNITS})\n"
                          "list(PREPEND UNITS duplicate.c)\n"
                          "target_compile_options(depcheck PRIVATE -Wall -DEXTRA=${PROJECT_VERSION_MAJOR})\n"
                          "target_link_libraries(depcheck PRIVATE calc)\n"
                          "add_executable(other duplicate.c)\n",
        "main.c": '#include <stdio.h>\n#include <calc.h>\n#ifdef INTERNAL\n#error leak\n#endif\n'
                  'int main(void){printf("resolved %d\\n",calc()+EXTRA);return 0;}\n',
        "duplicate.c": "#error wrong executable\n",
    }, ["libcalc>=2.9", "libseed=2.10-1"], ["cmake"])
    snapshot(root / "libcalc", "libcalc", {
        "Makefile": "SRC = calc.c\nOBJ = $(SRC:.c=.o)\nFACTOR = 4\n"
                    "CPPFLAGS := -I .\nCPPFLAGS += -D INTERNAL=$(FACTOR)\n"
                    "LDLIBS = -l seed\nlibcalc.a: $(OBJ)\n\tfalse\ncalc.o: calc.c calc.h\n"
                    "./calc.o: ./$(SRC)\n"
                    "OBJ = ignore.o\nFACTOR = 0\n",
        "calc.c": '#include <seed.h>\n#ifdef EXTRA\n#error leak\n#endif\n'
                  'int calc(void){return INTERNAL*seed();}\n',
        "calc.h": "int calc(void);\n", "ignore.c": "#error unrelated\n",
    }, ["libseed<3"], ["make"])
    snapshot(root / "libseed", "libseed", {
        "Makefile.am": "lib_LIBRARIES = libother.a libseed.a\nlibseed_a_SOURCES = seed.c seed.h\n"
                       "libother_a_SOURCES = other.c\nlibother_a_CPPFLAGS = -DINTERNAL\n",
        "other.c": "#error wrong library\n",
        "seed.h": "int seed(void);\n",
        "seed.c": "#if defined(INTERNAL)||defined(EXTRA)\n#error leak\n#endif\nint seed(void){return 10;}",
    }, tools=["automake"])


class Projects(unittest.TestCase):
    def test_make(self):
        files = {"Makefile": b"EXE=app\nOBJ=path/foo.o \\\n other.o\n$(EXE): $(OBJ)\n\tfalse\n"
                             b"other.o: src/bar.c\nCFLAGS=-Wall -DVALUE=3 -Isrc\n",
                 "path/foo.c": b"", "src/bar.c": b"", "ignore.c": b""}
        target = targets.select(files, "app")
        self.assertEqual(target.units, ["path/foo.c", "src/bar.c"])
        self.assertEqual(target.defines, ["VALUE=3"])
        self.assertEqual(target.includes, ["src"])

    def test_make_expansion_order(self):
        text = (b"DIR=src\nOBJ:=$(DIR)/main.o\nDIR=extra\nOBJ+=$(DIR)/other.o\n"
                b"NAME=tool\nall: $(NAME)\n$(NAME): $(OBJ)\nNAME=ignore\nOBJ=wrong.o\n"
                b"IMPL=src/app.c\nsrc/main.o: $(IMPL)\nIMPL=wrong.c\n"
                b"CPPFLAGS := -I $(DIR)\nCPPFLAGS := $(CPPFLAGS) -D FIRST\n"
                b"CPPFLAGS ?= -DIGNORED\nCPPFLAGS += -I $(DIR)/inc\n"
                b"CFLAGS ?= -D WHICH=$(DIR)\nCFLAGS += -I $(DIR)\nDIR=last\n"
                b"UNUSED := $(shell false)\ndocs: $(UNKNOWN)\n")
        files = {"Makefile": text, "src/app.c": b"", "extra/other.c": b"", "wrong.c": b""}
        target = targets.select(files, "app")
        self.assertEqual(target.units, ["src/app.c", "extra/other.c"])
        self.assertEqual(target.includes, ["extra", "extra/inc", "last"])
        self.assertEqual(target.defines, ["FIRST", "WHICH=last"])

    def test_make_reassigned_variables(self):
        text = (b"SRC=old.c\nFILES:=$(SRC)\nFILES=$(SRC)\nFILES+=$(SECOND)\n"
                b"SRC=app.c\nSECOND=lib.c\napp: $(FILES)\nSRC=wrong.c\nSECOND=wrong.c\n")
        files = {"Makefile": text, "app.c": b"", "lib.c": b"", "wrong.c": b""}
        self.assertEqual(targets.select(files, "app").units, ["app.c", "lib.c"])

    def test_make_multiple_rules(self):
        text = b"FILE=app.c\napp: $(FILE)\nFILE=lib.c\napp: $(FILE)\n"
        files = {"Makefile": text, "app.c": b"", "lib.c": b""}
        self.assertEqual(targets.select(files, "app").units, ["app.c", "lib.c"])
        with self.assertRaises(ValueError):
            targets.select({**files, "Makefile": b"app: $(UNKNOWN)\n" + text}, "app")
        with self.assertRaises(ValueError):
            targets.select({**files, "Makefile": (b"app: " + b"app.c " * 700 + b"\n") * 2}, "app")

    def test_make_object_lists(self):
        files = {"src/a.c": b"", "src/real.c": b"", "proxy.c": b"", "extra.c": b"", "inc.h": b""}
        for expr in (b"$(SRC:.c=.o)", b"${SRC:.c=.o}"):
            with self.subTest(expr=expr):
                text = (b"DIR=src\nSRC=$(DIR)/a.c proxy.c\n" + expr + b": inc.h\n"
                        b"proxy.o: src/real.c\napp: " + expr + b"\nSRC=extra.c\n")
                target = targets.select({**files, "Makefile": text}, "app")
                self.assertEqual(target.units, ["src/a.c", "src/real.c"])
                text = (b"SRC=proxy.c\nOLD:=" + expr + b"\nNEW=" + expr +
                        b"\nSRC=extra.c inc.h\napp: $(OLD) $(NEW)\nproxy.o: src/real.c\n")
                target = targets.select({**files, "Makefile": text}, "app")
                self.assertEqual(target.units, ["src/real.c", "extra.c"])

    def test_make_rule_aliases(self):
        files = {"src/a.c": b"#error wrong implicit source\n", "lib/real.c": b"",
                 "extra.c": b"", "api.h": b""}
        for text in (b"app: src/a.o\n./src/a.o: lib/real.c\n",
                     b"app: ./src/a.o\nsrc/a.o: lib/real.c\n",
                     b"all: ./tool\ntool: src/a.o\n././src/a.o: lib/real.c\n",
                     b"SRC:=$(wildcard ./src/*.c)\n./app: $(SRC:.c=.o)\n"
                     b"src/a.o: api.h\n./src/a.o: lib/real.c\n"):
            with self.subTest(text=text):
                self.assertEqual(targets.select({**files, "Makefile": text}, "app").units, ["lib/real.c"])
        text = b"app: src/a.o\n./app: extra.c\n./src/a.o: lib/real.c\n"
        self.assertEqual(targets.select({**files, "Makefile": text}, "app").units,
                         ["lib/real.c", "extra.c"])
        archive = b"./libcalc.a: ./src/a.o\nsrc/a.o: lib/real.c\n"
        self.assertEqual(targets.select({**files, "Makefile": archive}, "calc", True).units, ["lib/real.c"])
        for rule in (b"src/a.o: extra.c", b"src/a.o: $(UNSET)"):
            with self.subTest(rule=rule), self.assertRaises(ValueError):
                targets.select({**files, "Makefile": text + rule}, "app")
        for path in (b"./../alias.o", b"/alias.o", b"src/../alias.o"):
            text = b"app: " + path + b"\n" + path + b": lib/real.c\n"
            with self.subTest(path=path), self.assertRaises(ValueError):
                targets.select({**files, "Makefile": text}, "app")
        with self.assertRaises(ValueError):
            targets.select({**files, "Makefile": b"all: ./tool/\ntool: extra.c\n"}, "app")

    def test_make_repeated_object_sources(self):
        files = {"proxy.c": b"#error wrong implicit source\n", "src/real.c": b"",
                 "src/other.c": b"", "api.h": b""}
        base = b"app: proxy.o\nSRC=src/real.c\nproxy.o: $(SRC) api.h\n"
        for more in (b"proxy.o: src/real.c", b"./proxy.o: ././src/real.c api.h",
                     b"proxy.o: $(SRC) ./$(SRC)\nSRC=proxy.c"):
            with self.subTest(more=more):
                target = targets.select({**files, "Makefile": base + more}, "app")
                self.assertEqual(target.units, ["src/real.c"])
        for other in (b"src/other.c", b"src/Real.c", b"../src/real.c", b"/src/real.c",
                      b"src/../real.c", b"$(UNSET)", b"generated.inc"):
            with self.subTest(other=other), self.assertRaises(ValueError):
                targets.select({**files, "Makefile": base + b"./proxy.o: ./src/real.c " + other}, "app")

    def test_make_snapshot_wildcard(self):
        files = {p: b"" for p in ("a.c", "src/z.c", "src/b.c", "src/.hidden.c", "src/sub/c.c",
                                  "lib/x.c", "inc/api.h", "src/k.h", "other/real.c")}
        config = (b"D=src\nSRC := $(wildcard $(D)/*.c *.c)\nLATER = ${wildcard ${D}/*.c}\n"
                  b"D=lib\nOBJ = $(SRC:.c=.o)\napp: $(OBJ) ${LATER:.c=.o} $(wildcard inc/*.h)\n"
                  b"D=other\nsrc/z.o: other/real.c\n")
        target = targets.select({**files, "Makefile": config}, "app")
        self.assertEqual(target.units, ["src/b.c", "other/real.c", "a.c", "lib/x.c"])
        am = b"bin_PROGRAMS=app\napp_SOURCES=$(wildcard ./src/*.c lib/*.c)\n"
        self.assertEqual(targets.select({**files, "Makefile.am": am}, "app").units,
                         ["src/b.c", "src/z.c", "lib/x.c"])

    def test_make_wildcard_limits(self):
        for expr in (b"$(wildcard /*.c)", b"$(wildcard ../*.c)", b"$(wildcard **/*.c)",
                     b"$(wildcard *.cpp)", b"$(wildcard absent/*.c)", b"$(wildcard $(shell false))",
                     b"$(wildcard $(UNKNOWN)/*.c)", b"$($(FN) *.c)", b"$(wildcard *.c}",
                     b"$(wildcard *.c) " * 65):
            text = b"FN=wildcard\napp: " + expr
            with self.subTest(expr=expr[:48]), self.assertRaises(ValueError):
                targets.select({"Makefile": text, "app.c": b""}, "app")
        for text in (b"SRC:=$(wildcard $(D)/*.c)\nD=src\napp: $(SRC)",
                     b"SRC=$(wildcard *.c)\nOBJ=$(SRC:.c=.o)\napp: $(OBJ:.c=.o)"):
            with self.assertRaises(ValueError):
                targets.select({"Makefile": text, "app.c": b"", "src/app.c": b""}, "app")
        with self.assertRaises(ValueError):
            targets.select({"CMakeLists.txt": b"add_executable(app $(wildcard *.c))", "app.c": b""}, "app")
        files = {f"u{i}.c": b"" for i in range(25)}
        with self.assertRaisesRegex(ValueError, "expected 1-24"):
            targets.select({**files, "Makefile": b"app: $(wildcard *.c)"}, "app")
        with self.assertRaisesRegex(ValueError, "unresolved Make expression"):
            targets.select({**files, "Makefile": b"app: $(wildcard " + b"*.c " * 80 + b")"}, "app")

    def test_make_object_list_limits(self):
        for text in (b"app: $(SRC:.c=.o)\nSRC=app.c", b"SRC=$(SRC:.c=.o)\napp: $(SRC:.c=.o)",
                     b"SRC=app.c\napp: $(SRC:.c=.o}", b"SRC=app.c\napp: $(SRC:%.c=%.o)",
                     b"SRC=app.c\n$(SRC:.c=.o)\napp: app.c", b"SRC=../app.c\napp: $(SRC:.c=.o)",
                     b"SRC=app.c\napp: " + b"$(SRC:.c=.o) " * 65,
                     b"SRC=" + b"app.c " * 700 + b"\napp: $(SRC:.c=.o) $(SRC:.c=.o)"):
            with self.subTest(text=text[:80]), self.assertRaises(ValueError):
                targets.select({"Makefile": text, "app.c": b""}, "app")
        with self.assertRaises(ValueError):
            targets.select({"CMakeLists.txt": b"set(SRC app.c)\nadd_executable(app ${SRC:.c=.o})",
                            "app.c": b""}, "app")

    def test_make_unresolved_at_use(self):
        for text in (b"app: $(SRC)\nSRC=app.c", b"OBJ:=$(SRC)\nSRC=app.c\napp: $(OBJ)",
                     b"app: app.o\napp.o: $(SRC)\nSRC=app.c",
                     b"CFLAGS:=$(LATE)\nCFLAGS+=-Wall\nLATE=-DOK\napp: app.c",
                     b"BAD:=$(LATE)\nCFLAGS=$(BAD)\nLATE=-DOK\napp: app.c"):
            with self.subTest(text=text), self.assertRaises(ValueError):
                targets.select({"Makefile": text, "app.c": b""}, "app")

    def test_make_split_flags(self):
        files = {"app.c": b"", "inc/api.h": b""}
        common = b"DIR=inc\napp: app.o\n\tfalse\n"
        joined = common + b"CPPFLAGS=-Iinc -DVALUE=-2 -DDEBUG\nLDLIBS=-lcalc -lc\n"
        split = (common + b"CPPFLAGS=-I $(DIR) -D VALUE=-2\nCPPFLAGS+=-DDEBUG\n"
                 b"CFLAGS=-Wall -O2\nLDLIBS=-l calc -lc\n")
        target = targets.select({**files, "Makefile": split}, "app")
        self.assertEqual(target, targets.select({**files, "Makefile": joined}, "app"))
        self.assertEqual(target.includes, ["inc"])
        self.assertEqual(target.defines, ["VALUE=-2", "DEBUG"])
        self.assertEqual(target.links, ["calc", "c"])
        am = (b"bin_PROGRAMS=app\napp_SOURCES=app.c\nAM_CPPFLAGS=-I inc\n"
              b"app_CFLAGS=-D VALUE=-2 -D DEBUG\napp_LDADD=-l calc -l c\n")
        self.assertEqual(targets.select({**files, "Makefile.am": am}, "app"),
                         targets.Target("automake", ["app.c"], ["inc"], ["VALUE=-2", "DEBUG"], ["calc", "c"]))

    def test_make_flag_operands(self):
        for flags in (b"CPPFLAGS=-I\nCFLAGS=inc", b"CPPFLAGS=-I -Wall", b"CFLAGS=-D",
                      b"LDLIBS=-l", b"LDLIBS=-l -lc", b"CPPFLAGS=-I ../inc",
                      b"CPPFLAGS=-D XOS_RESERVED", b"CFLAGS=-D NAME=1;false",
                      b"LDLIBS=-l ../calc", b"CPPFLAGS=-I $(shell false)"):
            with self.subTest(flags=flags), self.assertRaises(ValueError):
                targets.select({"Makefile": b"app: app.c\n" + flags, "app.c": b""}, "app")

    def test_cmake(self):
        files = {"CMakeLists.txt": b'project(app C)\nadd_executable(app "src/a.c"\n b.c)\n'
                                   b'target_include_directories(app PRIVATE ${CMAKE_SOURCE_DIR}/inc)\n',
                 "src/a.c": b"", "b.c": b""}
        self.assertEqual(targets.select(files, "app").includes, ["inc"])

    def test_cmake_project_paths(self):
        config = (b"project(Demo C)\nset(ROOT ${Demo_SOURCE_DIR})\n"
                  b"add_executable(${CMAKE_PROJECT_NAME} ${PROJECT_SOURCE_DIR}/src/main.c)\n"
                  b"target_sources(Demo PRIVATE ${ROOT}/extra.c)\n"
                  b"target_include_directories(${PROJECT_NAME} PRIVATE ${Demo_SOURCE_DIR}/inc)\n")
        files = {"CMakeLists.txt": config, "src/main.c": b"", "extra.c": b""}
        self.assertEqual(targets.select(files, "demo-git"),
                         targets.Target("cmake", ["src/main.c", "extra.c"], ["inc"], [], []))

    def test_cmake_project_path_limits(self):
        for root in (b"${demo_SOURCE_DIR}", b"${Other_SOURCE_DIR}", b"${PROJECT_BINARY_DIR}",
                     b"${Demo_BINARY_DIR}", b"${PROJECT_SOURCE_DIR}/..", b"${Demo_SOURCE_DIR}/.."):
            config = b"project(Demo C)\nadd_executable(Demo " + root + b"/main.c)\n"
            with self.subTest(root=root), self.assertRaises(ValueError):
                targets.select({"CMakeLists.txt": config, "main.c": b""}, "demo")
        for var in (b"${PROJECT_SOURCE_DIR}", b"${Demo_SOURCE_DIR}", b"${CMAKE_PROJECT_NAME}"):
            config = b"set(EARLY " + var + b")\nproject(Demo C)\nadd_executable(Demo main.c)\n"
            with self.subTest(var=var), self.assertRaisesRegex(ValueError, "unknown build variable"):
                targets.select({"CMakeLists.txt": config, "main.c": b""}, "demo")

    def test_cmake_project_versions(self):
        config = (b"set(RELEASE 02.10.4.0)\nproject(Demo VERSION ${RELEASE} LANGUAGES C)\n"
                  b"add_executable(Demo v${PROJECT_VERSION_MAJOR}/main.c)\n"
                  b"target_compile_definitions(Demo PRIVATE FULL=${Demo_VERSION} "
                  b"MINOR=${CMAKE_PROJECT_VERSION_MINOR} PATCH=${Demo_VERSION_PATCH} "
                  b"TWEAK=${PROJECT_VERSION_TWEAK})\n"
                  b"project(Other LANGUAGES C VERSION 0)\n"
                  b"target_compile_definitions(Demo PRIVATE OLD=${Demo_VERSION_MAJOR} "
                  b"NEXT=${CMAKE_PROJECT_VERSION} NEW=X${PROJECT_VERSION_PATCH}X)\n")
        target = targets.select({"CMakeLists.txt": config, "v02/main.c": b""}, "demo-git")
        self.assertEqual(target.units, ["v02/main.c"])
        self.assertEqual(target.defines, ["FULL=02.10.4.0", "MINOR=10", "PATCH=4", "TWEAK=0",
                                          "OLD=02", "NEXT=0", "NEW=XX"])
        reset = (b"set(Demo_VERSION 9)\nset(PROJECT_VERSION_PATCH 8)\nproject(Demo C)\n"
                 b"add_executable(Demo main${Demo_VERSION}${PROJECT_VERSION_PATCH}.c)\n")
        self.assertEqual(targets.select({"CMakeLists.txt": reset, "main.c": b""}, "demo").units, ["main.c"])

    def test_cmake_version_limits(self):
        for version in (b"", b"v1", b"1..0", b"1.", b"1.2.3.4.5", b"2 VERSION 3", b"1 2",
                        b"-1", b"${UNKNOWN}"):
            config = b"project(Demo VERSION " + version + b" LANGUAGES C)\nadd_executable(Demo main.c)"
            with self.subTest(version=version), self.assertRaises(ValueError):
                targets.select({"CMakeLists.txt": config, "main.c": b""}, "demo")
        for prefix in (b"set(V ${PROJECT_VERSION})\nproject(Demo VERSION 1)",
                       b"project(Demo VERSION 1)\nset(V ${demo_VERSION})"):
            config = prefix + b"\nadd_executable(Demo main.c)"
            with self.subTest(prefix=prefix), self.assertRaisesRegex(ValueError, "unknown build variable"):
                targets.select({"CMakeLists.txt": config, "main.c": b""}, "demo")

    def test_cmake_definition_prefix(self):
        config = (b"set(OPTIONS -DDEBUG_MODE -DCOUNT=-2)\n"
                  b"add_compile_definitions(-DVERSION=12 GLOBAL)\n"
                  b"add_executable(app main.c)\nadd_executable(other alt.c)\n"
                  b"target_compile_definitions(other PRIVATE -DOTHER)\n"
                  b"target_compile_definitions(app PRIVATE ${OPTIONS} LOCAL=1 -DPRIVATE)\n")
        files = {"CMakeLists.txt": config, "main.c": b"", "alt.c": b""}
        target = targets.select(files, "app")
        self.assertEqual(target.defines, ["VERSION=12", "GLOBAL", "DEBUG_MODE",
                                          "COUNT=-2", "LOCAL=1", "PRIVATE"])
        for command in (b"add_compile_definitions(", b"target_compile_definitions(app PRIVATE "):
            for value in (b"-D", b"-D NAME", b"-D-DNAME", b"-DNAME=", b"-D1BAD",
                          b"-DXOS_INTERNAL", b"-DXLC_INTERNAL", b"-UDEBUG"):
                bad = config + command + value + b")\n"
                with self.subTest(command=command, value=value), self.assertRaisesRegex(
                        ValueError, "unsupported compile definition"):
                    targets.select({**files, "CMakeLists.txt": bad}, "app")

    def test_cmake_private_options(self):
        config = (b"add_executable(app main.c)\nadd_executable(other other.c)\n"
                  b"set(OPTS -Wall;-Wextra -DCOUNT=-2 -DPRIVATE)\n"
                  b"target_compile_options(other PRIVATE -DOTHER)\n"
                  b"target_compile_options(app PRIVATE ${OPTS})\nset(OPTS -DSTALE)\n"
                  b"target_compile_definitions(app PRIVATE BASIC=9)\n"
                  b"target_compile_options(app PRIVATE -Wpedantic -pedantic -DCOUNT=-2 -DLOCAL)\n")
        files = {"CMakeLists.txt": config, "main.c": b"", "other.c": b""}
        self.assertEqual(targets.select(files, "app"), targets.Target(
            "cmake", ["main.c"], [], ["BASIC=9", "COUNT=-2", "PRIVATE", "LOCAL"], []))
        self.assertEqual(targets.select(files, "other").defines, ["OTHER"])
        lib = b"add_library(calc STATIC calc.c)\ntarget_compile_options(calc PRIVATE -DBUILDING_CALC)"
        self.assertEqual(targets.select({"CMakeLists.txt": lib, "calc.c": b""}, "libcalc", True).defines,
                         ["BUILDING_CALC"])

    def test_cmake_private_option_limits(self):
        exe = b"add_executable(app main.c)\n"
        for args in (b"PRIVATE", b"PUBLIC -DGLOBAL", b"INTERFACE -DAPI", b"-DNO_SCOPE",
                     b"BEFORE PRIVATE -DBEGIN", b"PRIVATE -DOK PUBLIC -DEXPORT"):
            config = exe + b"target_compile_options(app " + args + b")"
            with self.subTest(args=args), self.assertRaises(ValueError):
                targets.select({"CMakeLists.txt": config, "main.c": b""}, "app")
        for option in (b"-D", b"-D NAME", b"-D1BAD", b"-DXOS_TEST", b"-DXLC_TEST", b"-DTEST=",
                       b"-Werror", b"-Wl,flag", b"-Xclang", b"-Iinc", b"-UOLD", b"-m64",
                       b"@args", b"SHELL:-DTEST", b"$<CONFIG:Debug>"):
            config = exe + b"target_compile_options(app PRIVATE -Wall " + option + b")"
            with self.subTest(option=option), self.assertRaises(ValueError):
                targets.select({"CMakeLists.txt": config, "main.c": b""}, "app")
        for config in (exe + b"target_compile_options(missing PRIVATE -Wall)",
                       b"target_compile_options(app PRIVATE -Wall)\n" + exe):
            with self.assertRaisesRegex(ValueError, "unknown CMake target"):
                targets.select({"CMakeLists.txt": config, "main.c": b""}, "app")
        config = b"add_library(api INTERFACE)\ntarget_compile_options(api PRIVATE -DLOCAL)"
        with self.assertRaisesRegex(ValueError, "interface libraries"):
            targets.select({"CMakeLists.txt": config, "api.h": b""}, "api", True)

    def test_cmake_snapshot_glob(self):
        config = (b"project(app C)\nset(SRC stale.c)\n"
                  b'file(GLOB SRC CONFIGURE_DEPENDS "${PROJECT_SOURCE_DIR}/src/*.c" inc/*.h src/*.c)\n'
                  b"add_executable(app ${SRC})\nfile(GLOB SRC *.c)\n"
                  b"target_sources(app PRIVATE ${SRC})\nfile(GLOB SRC absent/*.c)\n")
        files = {p: b"" for p in ("src/z.c", "src/a.c", "src/nested/b.c", "src2/x.c",
                                  "inc/api.h", "a.c", "main.c", "Src/c.c", "src/readme")}
        target = targets.select({**files, "CMakeLists.txt": config}, "app")
        self.assertEqual(target.units, ["src/a.c", "src/z.c", "a.c", "main.c"])
        # An empty result replaces the old variable, never retaining stale units.
        empty = b"set(SRC a.c)\nfile(GLOB SRC absent/*.c)\nadd_executable(app ${SRC})\n"
        with self.assertRaisesRegex(ValueError, "expected 1-24 C units"):
            targets.select({**files, "CMakeLists.txt": empty}, "app")

    def test_cmake_glob_limits(self):
        head = b"set(OP GLOB)\nset(VAR SRC)\n"
        for args in (b"GLOB_RECURSE SRC *.c", b"READ main.c SRC", b"${OP} SRC *.c",
                     b"GLOB ${VAR} *.c", b"GLOB CMAKE_C_FLAGS *.c", b"GLOB SRC",
                     b"GLOB SRC CONFIGURE_DEPENDS", b"GLOB SRC RELATIVE . *.c",
                     b"GLOB SRC /*.c", b"GLOB SRC ../*.c", b"GLOB SRC lib/../*.c",
                     b"GLOB SRC */*.c", b"GLOB SRC src/*.cpp", b"GLOB SRC src/m*.c"):
            text = head + b"file(" + args + b")\nadd_executable(app main.c)"
            with self.subTest(args=args), self.assertRaises(ValueError):
                targets.select({"CMakeLists.txt": text, "main.c": b""}, "app")
        text = b"file(GLOB SRC *.c *.h)\nadd_executable(app ${SRC})"
        for files, error in (({f"u{i}.c": b"" for i in range(25)}, "expected 1-24"),
                             ({f"{i:03d}" + "a" * 62 + ".h": b"" for i in range(125)}, "too large")):
            with self.subTest(error=error), self.assertRaisesRegex(ValueError, error):
                targets.select({**files, "CMakeLists.txt": text}, "app")

    def test_cmake_list_order(self):
        config = (b"set(TAIL src/c.c d.c)\nlist(APPEND SRC ${TAIL})\nset(TAIL wrong.c)\n"
                  b"list(PREPEND SRC a.c b.c)\nadd_executable(app ${SRC})\n"
                  b"list(APPEND SRC wrong.c)\nlist(APPEND EXTRA e.c;f.c)\n"
                  b"target_sources(app PRIVATE ${EXTRA})\nlist(PREPEND EXTRA wrong.c)\n"
                  b"set(DEFS LEVEL=2)\nlist(PREPEND DEFS READY)\n"
                  b"target_compile_definitions(app PRIVATE ${DEFS})\n")
        units = ["a.c", "b.c", "src/c.c", "d.c", "e.c", "f.c"]
        files = {name: b"" for name in units + ["wrong.c"]}
        target = targets.select({**files, "CMakeLists.txt": config}, "app")
        self.assertEqual(target.units, units)
        self.assertEqual(target.defines, ["READY", "LEVEL=2"])

    def test_cmake_list_limits(self):
        head = b"set(SRC app.c)\nset(OP APPEND)\nset(NAME SRC)\n"
        tail = b"\nadd_executable(app ${SRC})\n"
        for command in (b"list(REMOVE_ITEM SRC app.c)", b"list(APPEND)", b"list(APPEND SRC)",
                        b"list(APPEND ${NAME} app.c)", b"list(${OP} SRC app.c)",
                        b"list(APPEND CMAKE_MODULE_PATH inc)", b"list(APPEND SRC ../app.c)",
                        b"list(APPEND SRC ${UNKNOWN})", b"list(PREPEND SRC $<CONFIG>)"):
            with self.subTest(command=command), self.assertRaises(ValueError):
                targets.select({"CMakeLists.txt": head + command + tail, "app.c": b""}, "app")
        large = (b"list(APPEND UNUSED " + b"a" * 4200 + b")\n") * 2
        with self.assertRaisesRegex(ValueError, "CMake list too large"):
            targets.select({"CMakeLists.txt": head + large + tail, "app.c": b""}, "app")

    def test_automake(self):
        files = {"Makefile.am": b"bin_PROGRAMS = tool\ntool_SOURCES = run.c api.h\n",
                 "run.c": b"", "api.h": b"", "ignore.c": b""}
        self.assertEqual(targets.select(files, "tool").units, ["run.c"])
        self.assertEqual(targets.select(files, "renamed").units, ["run.c"])

    def test_automake_named_targets(self):
        am = (b"TOOLS=other my-tool\nbin_PROGRAMS=$(TOOLS)\nbin_PROGRAMS+=demo\n"
              b"AM_CPPFLAGS=-DGLOBAL\nmy_tool_SOURCES=main.c\nmy_tool_CFLAGS=-DLOCAL\n"
              b"my_tool_LDADD=-lcalc\nother_SOURCES=bad.c\nother_CPPFLAGS=-DBAD\n"
              b"other_LDADD=-lbad\ndemo_SOURCES=$(UNKNOWN)\n")
        files = {"Makefile.am": am, "main.c": b"", "bad.c": b"#error"}
        self.assertEqual(targets.select(files, "my-tool"),
                         targets.Target("automake", ["main.c"], [], ["GLOBAL", "LOCAL"], ["calc"]))
        files["Makefile.am"] = (b"lib_LIBRARIES=libbad.a libcalc.a\nlibbad_a_SOURCES=bad.c\n"
                                b"libcalc_a_SOURCES=main.c\nlibcalc_a_CPPFLAGS=-DAPI\n")
        for name in ("calc", "libcalc"):
            with self.subTest(name=name):
                self.assertEqual(targets.select(files, name, library=True),
                                 targets.Target("automake", ["main.c"], [], ["API"], []))

    def test_automake_ambiguous_targets(self):
        for names in (b"other Tool", b"tool tool", b"tool ../other", b"tool ;bad"):
            am = b"bin_PROGRAMS=" + names + b"\ntool_SOURCES=main.c\n"
            with self.subTest(names=names), self.assertRaises(ValueError):
                targets.select({"Makefile.am": am, "main.c": b""}, "tool")
        clash = b"bin_PROGRAMS=my_tool my-tool\nmy_tool_SOURCES=main.c\n"
        with self.assertRaisesRegex(ValueError, "ambiguous Automake variable prefix"):
            targets.select({"Makefile.am": clash, "main.c": b""}, "my-tool")
        for am in (b"lib_LIBRARIES=calc.a libcalc.a\ncalc_a_SOURCES=main.c\nlibcalc_a_SOURCES=main.c\n",
                   b"lib_LIBRARIES=libcalc.a libother.a\nlibother_a_SOURCES=other.h\n"):
            with self.subTest(am=am), self.assertRaises(ValueError):
                targets.select({"Makefile.am": am, "main.c": b"", "other.h": b""}, "calc", library=True)

    def test_config(self):
        files = {"Makefile.am": b"bin_PROGRAMS = app\napp_SOURCES = app.c\n",
                 "app.c": b"", "configure.ac": b"AC_INIT([app],[1.0])\nAC_CONFIG_HEADERS([config.h])\n"
                 b"AC_CHECK_HEADERS([stdio.h stdint.h])\nAC_OUTPUT\n"}
        config = targets.select(files, "app").config
        self.assertIn('#define PACKAGE_VERSION "1.0"', config)
        self.assertIn("#define HAVE_STDINT_H 1", config)
        for value in (b"AC_RUN_IFELSE([a])", b"AC_CHECK_HEADERS([unknown.h])"):
            with self.assertRaises(ValueError):
                targets.select({**files, "configure.ac": value}, "app")

    def test_multiline_autoconf_probes(self):
        checks = (b"AC_CHECK_HEADERS(\r\n  [stdio.h\tstrings.h\r\n   sys/time.h]\r\n)\r\n"
                  b"AC_CHECK_FUNCS(getopt\n\n  gmtime_r\tstrdup\n)\n")
        single = (b"AC_CHECK_HEADERS([stdio.h strings.h sys/time.h])\n"
                  b"AC_CHECK_FUNCS([getopt gmtime_r strdup])\n")
        files = {"app.c": b"", "Makefile.in": b"app: app.o\n"}
        base = b"AC_INIT(app.c)\nAC_CONFIG_HEADERS([config.h])\n"
        for name in ("configure.ac", "configure.in"):
            with self.subTest(name=name):
                target = targets.select({**files, name: base + checks + b"AC_OUTPUT\n"}, "app")
                self.assertEqual(target, targets.select({**files, name: base + single}, "app"))
                self.assertEqual(target.config, "#define HAVE_STDIO_H 1\n#define HAVE_SYS_TIME_H 1\n"
                                 "#define HAVE_GETOPT 1\n#define HAVE_GMTIME_R 1\n#define HAVE_STRDUP 1\n")

    def test_autoconf_probe_limits(self):
        for body in (b"[stdio.h\nunknown.h]", b"[stdio.h\n", b"[stdio.h\n[stdint.h]]",
                     b"[stdio.h],\n[yes]", b"[stdio.h\n$(false)]", b"[stdio.h\n`false`]",
                     b"[stdio.h\ndnl stdint.h]", b"[stdio.h]\n) AC_OUTPUT(", b"[\n \t]", b"\n"):
            with self.subTest(body=body), self.assertRaises(ValueError):
                targets.configure(b"AC_CHECK_HEADERS(" + body + b")", {})
        for config in (b"AC_CHECK_FUNCS([getopt\nfork])", b"AC_CHECK_FUNCS([\ngetopt\n]",
                       b"AC_CHECK_FUNCS([getopt\nAC_PROG_CC\n])", b"AC_INIT(\n[app],[1])"):
            with self.subTest(config=config), self.assertRaises(ValueError):
                targets.configure(config, {})

    def test_autoconf_i386_sizes(self):
        probes = (b"AC_CHECK_SIZEOF( [void *] )\nAC_CHECK_SIZEOF(void*)\n"
                  b"AC_CHECK_SIZEOF(char *)\nAC_CHECK_SIZEOF([char*])\n"
                  b"AC_CHECK_SIZEOF([signed short])\nAC_CHECK_SIZEOF(unsigned long)\n"
                  b"AC_CHECK_SIZEOF([long long])\nAC_CHECK_SIZEOF([size_t])\n")
        expected = ("#define SIZEOF_VOID_P 4\n#define SIZEOF_VOIDP 4\n"
                    "#define SIZEOF_CHAR_P 4\n#define SIZEOF_CHARP 4\n"
                    "#define SIZEOF_SIGNED_SHORT 2\n#define SIZEOF_UNSIGNED_LONG 4\n"
                    "#define SIZEOF_LONG_LONG 8\n#define SIZEOF_SIZE_T 4\n")
        files = {"app.c": b"", "Makefile.in": b"app: app.o\n"}
        for name in ("configure.ac", "configure.in"):
            with self.subTest(name=name):
                content = b"AC_INIT(app.c)\nAC_CONFIG_HEADERS([config.h])\n" + probes
                target = targets.select({**files, name: content}, "app")
                self.assertEqual(target.config, expected)
        for bad in ("unsigned void *", "unsigned size_t", "signed time_t", "unsigned off_t",
                    "signed unsigned int", "void **", "void", "$TYPE", "[int], [4]"):
            with self.subTest(bad=bad), self.assertRaisesRegex(ValueError, "unsupported size probe"):
                targets.configure(f"AC_CHECK_SIZEOF({bad})".encode("ascii"), {})

    def test_configure_in(self):
        files = {"app.c": b"", "configure.in": b'AC_INIT(app.c)\nAC_CONFIG_HEADER(config.h)\n'
                 b'PRODUCT=app\nAC_DEFINE_UNQUOTED(PRODUCT, "$PRODUCT")\nAC_SUBST(PRODUCT)\n'
                 b'AC_CHECK_SIZEOF(unsigned long long)\nAC_CHECK_FUNCS([getopt gmtime_r])\n'
                 b'AC_CHECK_HEADERS([sys/time.h])\nAC_OUTPUT(Makefile)\n',
                 "Makefile.in": b"PRODUCT=@PRODUCT@\nCFLAGS=@CFLAGS@\n$(PRODUCT): $(PRODUCT).o\n\tfalse\n"}
        target = targets.select(files, "app")
        self.assertEqual(target.system, "autoconf")
        self.assertEqual(target.units, ["app.c"])
        for item in ('PRODUCT "app"', 'SIZEOF_UNSIGNED_LONG_LONG 8', 'HAVE_GETOPT 1',
                     'HAVE_GMTIME_R 1', 'HAVE_SYS_TIME_H 1'):
            self.assertIn('#define ' + item, target.config)
        for extra in (b'PKG=$(false)', b'AC_DEFINE_UNQUOTED(XOS_RESERVED, "$PRODUCT")',
                      b'AC_FUNC_MMAP', b'AC_CHECK_FUNCS([fork])', b'LONG=' + b'a' * 97):
            with self.subTest(extra=extra), self.assertRaises(ValueError):
                targets.select({**files, "configure.in": files["configure.in"] + extra}, "app")
        with self.assertRaises(ValueError):
            targets.select({**files, "configure.ac": b""}, "app")

    def test_cmake_declarations(self):
        config = (b'project(app C)\nset(CMAKE_C_STANDARD 11)\ninclude_directories(inc)\n'
                  b'add_compile_definitions(API=3)\nadd_definitions(-DREADY)\n'
                  b'add_executable(app main.c)\ntarget_sources(app PRIVATE foo.c)\n'
                  b'target_compile_features(app PRIVATE c_std_99)\n')
        docs = (b'add_custom_command(OUTPUT app.1.gz COMMAND gzip -c -9 app.1 > app.1.gz DEPENDS app.1)\n'
                b'add_custom_target(doc ALL DEPENDS app.1.gz)\n')
        files = {"main.c": b"", "foo.c": b"", "CMakeLists.txt": config + docs}
        target = targets.select(files, "app")
        self.assertEqual(target.units, ["main.c", "foo.c"])
        self.assertEqual(target.includes, ["inc"])
        self.assertEqual(target.defines, ["API=3", "READY"])
        for tail in (docs.replace(b"gzip", b"other"), docs.replace(b"app.1.gz", b"file.c"),
                     b"add_custom_target(foo COMMAND false)", b"target_compile_features(app PRIVATE cxx_std_11)",
                     b"target_sources(app PRIVATE ../foo.c)"):
            with self.subTest(tail=tail), self.assertRaises(ValueError):
                targets.select({**files, "CMakeLists.txt": config + tail}, "app")

    def test_reject_dynamic(self):
        for text in (b"app: $(shell echo x.c)", b"app: x.c\nCPPFLAGS=-I../private",
                     b"app: x.c\nCFLAGS=-DVALUE=1;echo", b"app: x.c\ninclude local.mk",
                     b"X=$(X)\napp: $(X)", b"app: missing.c", b"ifeq (1,1)\napp: x.c\nendif"):
            with self.subTest(text=text), self.assertRaises(ValueError):
                targets.select({"Makefile": text, "x.c": b""}, "app")
        for text in (b"execute_process(COMMAND echo hi)", b"add_subdirectory(other)",
                     b"set(CMAKE_C_FLAGS -DOTHER)\nadd_executable(app x.c)",
                     b"add_executable(app ../x.c)", b"add_executable(app ${MISSING})"):
            with self.subTest(text=text), self.assertRaises(ValueError):
                targets.select({"CMakeLists.txt": text, "x.c": b""}, "app")

    def test_versions(self):
        for spec in ("libx", "libx>=2.9", "libx<3", "libx=2.10", "libx=2.10-1"):
            self.assertTrue(auto.satisfies("2.10-1", *auto.requirement(spec)[1:]))
        for spec in ("libx=2.10-2", "libx<2.10", "libx>=3"):
            self.assertFalse(auto.satisfies("2.10-1", *auto.requirement(spec)[1:]))
        for spec in ("../lib", "lib | lib2", "lib>=2:1", "lib!=1"):
            with self.assertRaises(ValueError):
                auto.requirement(spec)
        with self.assertRaises(ValueError):
            auto.satisfies("2.1rc1-1", ">", "2.1")

    def test_dependency_version_preflight(self):
        with patch.object(sys, "path", [str(ROOT), *sys.path]):
            from ports.aur.network import mirror
        for spec in ("libx>=2.1rc1", "libx<1..2", "libx>2-1.1", "libx<=1-"):
            with self.subTest(spec=spec), self.assertRaisesRegex(ValueError, "ordered dependencies"):
                auto.requirement(spec)
        self.assertTrue(auto.satisfies("2.10-1", *auto.requirement("libx>=02.010-01")[1:]))
        self.assertTrue(auto.satisfies("2.1rc1-1", *auto.requirement("libx=2.1rc1")[1:]))
        self.assertFalse(auto.satisfies("2.10-1", *auto.requirement("libx=02.010-01")[1:]))

        with tempfile.TemporaryDirectory(dir=auto.cc.BUILD) as tmp, \
                patch.object(auto, "collect", side_effect=AssertionError("unexpected source read")):
            root = Path(tmp).resolve()
            snapshot(root / "demo", "demo", {"demo.c": ""}, ["libx>=2.1rc1"])
            with self.assertRaisesRegex(ValueError, "ordered dependencies"):
                mirror.fetch("demo", root / "demo")
            with self.assertRaisesRegex(ValueError, "ordered dependencies"):
                xaur.automatic("demo", root / "demo", root)

    def test_guest_dependency_slots(self):
        with patch.object(sys, "path", [str(ROOT), str(ROOT / "ports/aur/client"), *sys.path]):
            from ports.aur.client import build as client
            from ports.aur.network import mirror

        def edges(dep, count):
            return ["glibc", "gcc-libs"] + [dep + ">=1"] * count

        for app, lib in ((12, 12), (13, 12), (12, 13)):
            with self.subTest(app=app, lib=lib), tempfile.TemporaryDirectory(dir=auto.cc.BUILD) as tmp:
                root = Path(tmp).resolve()
                inputs = root / "inputs"
                snapshot(inputs, "demo", {"demo.c": "int main(void){return 0;}\n"}, edges("api", app))
                snapshot(inputs / "deps/api", "api", {"api.h": "#define API 1\n"}, edges("seed", lib))
                snapshot(inputs / "deps/seed", "seed", {"seed.h": "#define SEED 1\n"})
                hashes = {p.relative_to(root).as_posix(): sha256(p.read_bytes()).hexdigest()
                          for p in inputs.rglob("*") if p.is_file()}
                names = ["seed", "api", "demo"]
                manifest = dict(name="demo", projects=[{"name": n} for n in names], sha256=hashes)
                (root / "manifest.json").write_text(json.dumps(manifest), encoding="ascii")
                if max(app, lib) == 12:
                    staged = list(client.checked_packages(root))
                    self.assertEqual([name for name, _, _ in staged], names)
                    for name, info, archive in staged:
                        source = inputs if name == "demo" else inputs / "deps" / name
                        self.assertEqual(mirror.fetch(name, source)[1], info + archive)
                else:
                    with self.assertRaisesRegex(ValueError, "too many xaur dependencies"):
                        list(client.checked_packages(root))
                    with self.assertRaisesRegex(ValueError, "too many xaur dependencies"):
                        if app == 13:
                            mirror.fetch("demo", inputs)
                        else:
                            mirror.fetch("api", inputs / "deps/api")

    def test_graph(self):
        graph = {"app": ["a", "b"], "a": ["c"], "b": ["c"], "c": []}
        seen = []
        def load(key, library):
            self.assertEqual(library, key != "app")
            seen.append(key)
            return auto.Project(key, "1-1", "", [], None, {}, {},
                                targets.Target("direct", [], [], [], []), graph[key], None)
        self.assertEqual(list(auto.resolve("app", load)), ["c", "a", "b", "app"])
        self.assertEqual(seen.count("c"), 1)
        graph["b"] = ["c>=2"]
        with self.assertRaisesRegex(ValueError, "needs c>=2"):
            auto.resolve("app", load)
        graph["c"] = ["app"]
        with self.assertRaisesRegex(ValueError, "cycle"):
            auto.resolve("app", load)

    def test_offline_missing_and_corrupt(self):
        with tempfile.TemporaryDirectory(dir=auto.cc.BUILD) as tmp, \
                patch.object(xaur, "inspect", side_effect=AssertionError("network")), \
                patch.object(auto.cc, "build", side_effect=AssertionError("compiler")):
            root = Path(tmp)
            tree(root)
            with self.assertRaisesRegex(ValueError, "missing dependency libcalc"):
                xaur.automatic("depcheck", root / "depcheck")
            (root / "libseed/seed.c").write_bytes(b"changed")
            with self.assertRaisesRegex(ValueError, "sha256 mismatch"):
                xaur.automatic("depcheck", root / "depcheck", root)
            with self.assertRaises(ValueError):
                xaur.automatic("depcheck", root / "depcheck", fetch_deps=True)

    def test_direct_build_tools(self):
        with patch.object(sys, "path", [str(ROOT), *sys.path]):
            from ports.aur.network import mirror
        with tempfile.TemporaryDirectory(dir=auto.cc.BUILD) as tmp, \
                patch.object(xaur, "inspect", side_effect=AssertionError("network")), \
                patch.object(auto.cc, "build", side_effect=AssertionError("compiler")):
            root = Path(tmp).resolve()
            pins = root / "pins"
            pins.mkdir()
            args = ("192.168.1.8", 8080, root)
            snapshot(root / "api", "api", {"api.h": "#define RESULT 42\n"}, tools=["gcc"])
            snapshot(root / "app", "app", {"app.c": '#include <api.h>\nint main(void){return RESULT;}\n'},
                     ["api"], ["gcc"])
            with patch.object(auto, "build", lambda work, key, load: auto.resolve(key, load)):
                graph = xaur.automatic("app", root / "app", root)
            self.assertEqual([p.target.system for p in graph.values()], ["direct", "direct"])
            for tool in ("cmake", "make", "automake", "autoconf"):
                snapshot(root / tool, tool, {"main.c": "int main(void){return 1;}\n"}, tools=["gcc", tool])
                with self.subTest(tool=tool), self.assertRaisesRegex(ValueError, "missing supported build file"):
                    xaur.automatic(tool, root / tool, root)
                with self.subTest(tool=tool), self.assertRaisesRegex(ValueError, "missing supported build file"):
                    mirror.prepare_tree(pins, ["app", tool], *args)
                self.assertEqual(list(pins.iterdir()), [])
            snapshot(root / "lib", "lib", {"lib.h": ""}, tools=["cmake"])
            snapshot(root / "consumer", "consumer", {"main.c": "int main(void){return 0;}\n"}, ["lib"])
            with self.assertRaisesRegex(ValueError, "missing supported build file"):
                mirror.prepare_tree(pins, ["consumer"], *args)
            self.assertEqual(list(pins.iterdir()), [])
            dirs = mirror.prepare_tree(pins, ["app"], *args)
            self.assertEqual([mirror.checked_pin(d)["units"] for d in dirs], [["app.c"], []])

    def test_sync_install_names(self):
        with patch.object(sys, "path", [str(ROOT), *sys.path]):
            from ports.aur.network import mirror
        with tempfile.TemporaryDirectory(dir=auto.cc.BUILD) as tmp:
            root = Path(tmp).resolve()
            pins = root / "pins"
            pins.mkdir()
            args = ("192.168.1.8", 8080)
            with patch.object(mirror, "fetch", side_effect=AssertionError("unexpected fetch")):
                for name in ("xaur", "pacman"):
                    with self.subTest(name=name), self.assertRaisesRegex(ValueError, "reserved"):
                        mirror.prepare_tree(pins, ["demo", name], *args)
                self.assertEqual(list(pins.iterdir()), [])

            # Only the executable becomes an installation target.
            snapshot(root / "xaur", "xaur", {"api.h": "#define RESULT 42\n"})
            snapshot(root / "xaur-demo", "xaur-demo", {
                "main.c": "#include <api.h>\nint main(void){return RESULT;}\n"}, ["xaur"])
            dirs = mirror.prepare_tree(pins, ["xaur-demo"], *args, repo=root)
            self.assertEqual([mirror.checked_pin(d)["base"] for d in dirs], ["xaur-demo", "xaur"])

    def test_sync_unit_budget(self):
        # Import the AUR mirror explicitly, not the desktop scripts/mirror.py.
        with patch.object(sys, "path", [str(ROOT), *sys.path]):
            from ports.aur.network import mirror
        with tempfile.TemporaryDirectory(dir=auto.cc.BUILD) as tmp, \
                patch.object(xaur, "inspect", side_effect=AssertionError("network")):
            root = Path(tmp)
            tree(root)
            snapshot(root / "headers", "headers", {"api.h": "int api(void);\n"})
            for name, count in (("limit", 12), ("over", 13)):
                files = {f"u{i}.c": f"int u{i};\n" for i in range(count)}
                snapshot(root / name, name, files, ["libcalc", "libseed", "headers"])
            # The limit graph needs 9 shared nodes, 4 per base, 25 archive
            # members and 14 objects. One extra header exceeds RAMFS at link.
            crowded = {f"u{i}.c": f"int u{i};\n" for i in range(12)}
            crowded["extra.h"] = "int extra(void);\n"
            snapshot(root / "crowded", "crowded", crowded, ["libcalc", "libseed", "headers"])
            # libcalc also needs libseed. Only calc.c is selected from libcalc.
            # The two executables share source pins but link independently.
            pins = root / "pins"
            pins.mkdir()
            args = ("192.168.1.8", 8080, root)
            with self.assertRaisesRegex(ValueError, "over: 15 C units.*14"):
                mirror.prepare_tree(pins, ["depcheck", "over"], *args)
            self.assertEqual(list(pins.iterdir()), [])
            with self.assertRaisesRegex(ValueError, "crowded: .*65 RAMFS nodes.*64"):
                mirror.prepare_tree(pins, ["limit", "crowded"], *args)
            self.assertEqual(list(pins.iterdir()), [])
            dirs = mirror.prepare_tree(pins, ["depcheck", "limit"], *args)
            self.assertEqual([d.name for d in dirs], ["depcheck", "libcalc", "libseed", "limit", "headers"])
            records = {d.name: mirror.checked_pin(d) for d in dirs}
            self.assertEqual(records["depcheck"]["version"], "2.10-1")
            self.assertEqual(records["libcalc"]["units"], ["calc.c"])
            self.assertIn("ignore.c", records["libcalc"]["members"])
            self.assertEqual(records["headers"]["units"], [])
            self.assertEqual(len(records["limit"]["units"]), 12)

    def test_sync_link_nodes(self):
        with patch.object(sys, "path", [str(ROOT), *sys.path]):
            from ports.aur.network import mirror
        # One package with one C file links directly. Shared ancestors count
        # once within a base, but each base gets a separate extracted tree.
        files = [".xaur-plan", "main.c", "inc/sub/a.h", "inc/sub/b.h"]
        self.assertEqual(mirror.sync_link_nodes({"app": files}, 1), 9 + 4 + 4 + 2)
        self.assertEqual(mirror.sync_link_nodes({"app": files + ["util.c"]}, 2), 9 + 4 + 5 + 2 + 2)
        graph = {"app": files, "headers": [".xaur-plan", "inc/sub/lib.h"]}
        self.assertEqual(mirror.sync_link_nodes(graph, 1), 9 + 8 + 6 + 4 + 1)

    def test_sync_block_budget(self):
        with patch.object(sys, "path", [str(ROOT), *sys.path]):
            from ports.aur.network import mirror
        with tempfile.TemporaryDirectory(dir=auto.cc.BUILD) as tmp, \
                patch.object(xaur, "inspect", side_effect=AssertionError("network")):
            root = Path(tmp).resolve()
            # Each header-only package needs 51 data blocks, a generated
            # plan and two cache files. The empty file costs no blocks.
            headers = {"api.h": " " * (51 * 4096), "empty.h": ""}
            snapshot(root / "shared", "shared", headers)
            snapshot(root / "part", "part", headers, ["shared"])
            for name, extra in (("fit", 0), ("over", 1)):
                snapshot(root / name, name, {name + ".c": " " * (45 * 4096 + extra)},
                         ["part", "shared"])
            # 54 + 54 + 47 source/cache blocks plus four required binaries
            # and one intermediate object. This is a lower bound only.
            pins = root / "pins"
            pins.mkdir()
            args = ("192.168.1.8", 8080, root)
            with self.assertRaisesRegex(ValueError, "over: .*161 RAMFS blocks.*160"):
                mirror.prepare_tree(pins, ["fit", "over"], *args)
            self.assertEqual(list(pins.iterdir()), [])
            dirs = mirror.prepare_tree(pins, ["fit"], *args)
            self.assertEqual({d.name: mirror.checked_pin(d)["source_blocks"] for d in dirs},
                             {"fit": 47, "part": 54, "shared": 54})

    def test_sync_license_budget(self):
        with patch.object(sys, "path", [str(ROOT), *sys.path]):
            from ports.aur.network import mirror
        with tempfile.TemporaryDirectory(dir=auto.cc.BUILD) as tmp, \
                patch.object(xaur, "inspect", side_effect=AssertionError("network")):
            root = Path(tmp).resolve()
            snapshot(root / "shared", "shared", {"api.h": ""}, licenses=[
                "MIT", "ISC", "Zlib", "Apache-2.0", "BSD-2-Clause", "BSD-3-Clause"])
            snapshot(root / "part", "part", {"part.h": ""}, ["shared"], licenses=["MIT", "GPL3"])
            # Each root has its own budget. The guest trims outer spaces
            # and compares labels case-sensitively across the entire graph.
            for name, labels in (("first", [" MIT", "BSL-1.0"]), ("second", ["MPL-2.0"]),
                                 ("over", ["mit", "BSL-1.0"])):
                snapshot(root / name, name, {name + ".c": "int main(void){return 0;}\n"},
                         ["part"], licenses=labels)
            pins = root / "pins"
            pins.mkdir()
            args = ("192.168.1.8", 8080, root)
            with self.assertRaisesRegex(ValueError, "over: 9 distinct licenses.*8"):
                mirror.prepare_tree(pins, ["first", "over"], *args)
            self.assertEqual(list(pins.iterdir()), [])
            dirs = mirror.prepare_tree(pins, ["first", "second"], *args)
            self.assertEqual([d.name for d in dirs], ["first", "part", "shared", "second"])

    def test_sync_macro_lengths(self):
        with patch.object(sys, "path", [str(ROOT), *sys.path]):
            from ports.aur.network import mirror
        with tempfile.TemporaryDirectory(dir=auto.cc.BUILD) as tmp, \
                patch.object(xaur, "inspect", side_effect=AssertionError("network")):
            root = Path(tmp)
            pins = root / "pins"
            pins.mkdir()
            args = ("192.168.1.8", 8080, root)
            key = "M" * 63
            full = key + "=" + "1" * 16
            for name, macro in (("fit", full), ("bare", key + "X"),
                                ("assigned", key + "X=1"), ("long", full + "1")):
                snapshot(root / name, name, {
                    "Makefile": f"CPPFLAGS=-D{macro}\n{name}: main.o\n",
                    "main.c": "int main(void){return 0;}\n"})
            for name, error in (("bare", "macro name"), ("assigned", "macro name"),
                                ("long", "guest plan field")):
                with self.subTest(name=name), self.assertRaisesRegex(ValueError, error):
                    mirror.prepare_tree(pins, ["fit", name], *args)
                self.assertEqual(list(pins.iterdir()), [])
            directories = mirror.prepare_tree(pins, ["fit"], *args)
            self.assertEqual(mirror.checked_pin(directories[0])["define_count"], 1)

    def test_sync_argument_budget(self):
        with patch.object(sys, "path", [str(ROOT), *sys.path]):
            from ports.aur.network import mirror

        def flags(n):
            return "CPPFLAGS=-I . " + " ".join(f"-DF{i}" for i in range(n)) + "\n"

        with tempfile.TemporaryDirectory(dir=auto.cc.BUILD) as tmp, \
                patch.object(xaur, "inspect", side_effect=AssertionError("network")):
            root = Path(tmp)
            snapshot(root / "shared", "shared", {"shared.h": "int shared(void);\n"})
            # Each sibling sees two roots. Its definitions must stay local.
            for lib in ("left", "right"):
                snapshot(root / lib, lib, {"Makefile": flags(10) + f"{lib}.a: lib.o\n",
                                           "lib.c": f"int {lib};\n"}, ["shared>=2.10"])
            for name, count in (("limit", 8), ("over", 9)):
                snapshot(root / name, name, {"Makefile": flags(count) + f"{name}: main.o\n",
                                             "main.c": "int main(void){return 0;}\n"}, ["left", "right"])
            # Autoconf adds one more definition when config.h is generated.
            snapshot(root / "config", "config", {
                "configure.in": "AC_INIT(main.c)\nAC_CONFIG_HEADER(config.h)\nAC_OUTPUT(Makefile)\n",
                "Makefile.in": flags(11) + "config: main.o\n", "main.c": "int main(void){return 0;}\n"})
            pins = root / "pins"
            pins.mkdir()
            args = ("192.168.1.8", 8080, root)
            for name, counts in (("over", "includes=4, defines=9"), ("config", "includes=1, defines=12")):
                error = "17 compiler arguments.*" + counts
                with self.subTest(name=name), self.assertRaisesRegex(ValueError, error):
                    mirror.prepare_tree(pins, ["limit", name], *args)
                self.assertEqual(list(pins.iterdir()), [])
            dirs = mirror.prepare_tree(pins, ["limit"], *args)
            self.assertEqual([d.name for d in dirs], ["limit", "left", "shared", "right"])
            self.assertEqual([mirror.checked_pin(d)["define_count"] for d in dirs], [8, 10, 0, 10])

    def test_fetch_opt_in(self):
        with tempfile.TemporaryDirectory(dir=auto.cc.BUILD) as tmp:
            root = Path(tmp)
            tree(root)
            fetched = []
            def inspect(key, checkout):
                fetched.append(key)
                return "test", {".SRCINFO": (root / key / ".SRCINFO").read_bytes()}

            def read(repo, rev, filename, limit):
                return (root / repo.parent.name / filename).read_bytes()

            with patch.object(xaur, "inspect", inspect), patch.object(xaur, "git_blob", read), \
                    patch.object(auto, "build", lambda work, key, load: auto.resolve(key, load)):
                with self.assertRaisesRegex(ValueError, "missing dependency"):
                    xaur.automatic("depcheck")
                self.assertEqual(fetched, ["depcheck"])
                fetched.clear()
                xaur.automatic("depcheck", fetch_deps=True)
                self.assertEqual(fetched, ["depcheck", "libcalc", "libseed"])

    def test_legacy_digest_refused(self):
        with tempfile.TemporaryDirectory(dir=auto.cc.BUILD) as tmp:
            path = Path(tmp) / "xdump"
            snapshot(path, "xdump", {"xdump.c": "int main(void){return 0;}"})
            info = path / ".SRCINFO"
            info.write_bytes(info.read_bytes().replace(b"sha256sums", b"sha1sums"))
            with self.assertRaisesRegex(ValueError, "sha1sums"):
                xaur.automatic("xdump", path)


def integration():
    with tempfile.TemporaryDirectory(dir=auto.cc.BUILD, prefix="obj_dep_") as tmp:
        root = Path(tmp)
        tree(root)
        result = xaur.automatic("depcheck", root / "depcheck", root)
    info = json.loads((result / "manifest.json").read_bytes())
    if [p["target"]["system"] for p in info["projects"]] != ["automake", "make", "cmake"]:
        raise AssertionError(info)
    other = xaur.automatic("depcheck", result / "inputs")
    if (result / "depcheck.elf").read_bytes() != (other / "depcheck.elf").read_bytes():
        raise AssertionError("offline rebuild changed ELF")
    subprocess.run([sys.executable, "-B", ROOT / "tests/aur_auto_i386.py", other], check=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--guest", action="store_true")
    args = parser.parse_args()
    auto.cc.BUILD.mkdir(exist_ok=True)
    if not unittest.main(argv=[sys.argv[0]], exit=False).result.wasSuccessful():
        sys.exit(1)
    if args.guest:
        integration()
