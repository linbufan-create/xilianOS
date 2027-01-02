# Automatic C targets and time support

The host's `scripts/xaur.py --auto` pipeline reads a subset of build metadata.
It does not run `PKGBUILD`, `configure`, M4, Make recipes, CMake commands or
feature-test binaries. Use reviewed source snapshots. The resulting binary
still contains the package's C code and should only be run if trusted.

## Accepted declarations

- With no build file, `--auto` and `--sync` accept direct C sources and
  header-only dependencies that declare either no build tools or only
  `makedepends = gcc`. The existing compiler still builds the package.
  This does not install GCC or guarantee support for GCC extensions.
  Declarations of Make, CMake, Automake or Autoconf require a supported
  build file so the planner cannot silently substitute all C files.
- The Make parser expands `:=` at assignment and rule prerequisites
  when it reads each rule. Later assignments cannot change an earlier
  rule's source list. Variables set with `=` or a new `?=` expand on use.
  An existing variable keeps its expansion mode with `+=`. The parser
  rejects unresolved inputs to the chosen target, including forward
  references in immediate expressions.
- Make accepts `$(SRC:.c=.o)` and `${SRC:.c=.o}` in variables, target
  lists and prerequisites. Each word ending in `.c` becomes an object
  name. Other words stay unchanged. An explicit object rule can select
  a different C source. The source list can reference plain variables.
  Leading `./` prefixes do not change a Make rule's identity. For example,
  `app: src/a.o` and `./src/a.o: lib/real.c` select `lib/real.c` even if
  `src/a.c` also exists. Repeating `./lib/real.c` in the same rule or a
  separate dependency rule for that object selects the file once. Two
  distinct C paths for one object are rejected. Path matching preserves case.
- Make and Automake accept `SRC := $(wildcard src/*.c lib/*.c)` and
  `OBJ = $(SRC:.c=.o)`. Each pattern matches only immediate, non-hidden
  files in the verified snapshot. Matches are sorted per pattern and
  concatenated in declaration order. Directory variables such as
  `$(wildcard $(DIR)/*.h)` follow the assignment rules above. Only
  `*.c` and `*.h` are supported. An expression with no matches is
  rejected to avoid compiling an unrelated implicit source. Nested
  object substitutions, pattern replacements and other Make functions
  are outside this subset.
- Make and Automake flag variables accept both joined and separate
  operands, such as `-Iinc` or `-I inc`, `-DLEVEL=2` or `-D LEVEL=2`,
  and `-lcalc` or `-l calc`. An option and its operand must occur in the
  same expanded variable. Include paths remain relative to the project.
  Library names must match a declared dependency (with or without its
  `lib` prefix) or the built-in C runtime (`-lc`).
- Automake selects a sole program or static library even if its name
  differs from the package name. For several plain target names, a
  package named `calc` must match exactly one `calc` in `bin_PROGRAMS`
  or exactly one of `calc.a` and `libcalc.a` in `lib_LIBRARIES` for
  a dependency. The selected target needs an explicit `_SOURCES` list.
  Other targets' private flags and sources are ignored. Names such as
  `my-tool` and `my_tool` cannot both identify the selected prefix
  because they share `my_tool_SOURCES`.
- One top-level build input selects the target. `Makefile.in` requires
  `configure.in` or `configure.ac`. `Makefile.am` may also use one of these.
  The parser recognizes literal package/version and legacy source-file
  `AC_INIT` forms, `AC_CONFIG_HEADER(S)` for `config.h`, `AC_OUTPUT(Makefile)`,
  simple literal assignments, `AC_SUBST` and quoted `AC_DEFINE_UNQUOTED`
  references to those assignments. The generated header uses the i386 profile,
  independent of the host's installed headers and word size.
- `AC_CHECK_HEADERS`, `AC_CHECK_FUNCS` and `AC_CHECK_SIZEOF` are limited to
  known declarations in `scripts/aur_targets.py`. Header and function lists
  may span lines and use spaces or tabs between names. For example,
  `AC_CHECK_HEADERS([stdio.h sys/time.h])` can put each header on a
  separate line. The parser rejects empty lists, nested macros and
  action arguments. A listed function denotes
  link availability only. For instance `mmap` has restricted mapping modes.
  `AC_FUNC_MMAP`, arbitrary run tests and unknown probes fail. The optional
  `strings.h` probe is recognized as absent. A generated configuration header
  requires an explicit `config.h` declaration.
- `AC_CHECK_SIZEOF([void *])` defines `SIZEOF_VOID_P` as 4 on i386.
  The literal spelling matters. For example, `char *` gives `SIZEOF_CHAR_P`
  and `char*` gives `SIZEOF_CHARP`. The parser accepts these two pointer
  types, `size_t`, `off_t`, `time_t` and the integer types `char`, `short`,
  `int`, `long` and `long long`. Only the integer types allow a `signed`
  or `unsigned` prefix.
- After `project(Demo C)`, both `${PROJECT_NAME}` and `${CMAKE_PROJECT_NAME}`
  expand to `Demo` even if the package is named `demo-git`. Use
  `${PROJECT_SOURCE_DIR}/src/main.c` or `${Demo_SOURCE_DIR}/inc` for paths
  relative to the snapshot root. The project-specific variable is
  case-sensitive and requires a simple identifier. The parser does not
  provide binary directory variables or follow parent-directory paths.
- `project(Demo VERSION 2.10.4 LANGUAGES C)` sets `PROJECT_VERSION`,
  `CMAKE_PROJECT_VERSION` and `Demo_VERSION` to `2.10.4`. Each also has
  `_MAJOR`, `_MINOR`, `_PATCH` and `_TWEAK` components. Use a single
  `VERSION` keyword with one to four decimal components in the named
  argument form. Leading zeros are preserved and missing components expand
  to empty strings. Package versions still come from `.SRCINFO`.
- CMake accepts `list(APPEND SRC a.c b.c)` and `list(PREPEND SRC main.c)`.
  A new list starts empty. Elements expand when added, in the order
  given. Later edits leave earlier target declarations unchanged.
  Use a literal operation, a plain variable name and at least one item.
  Each expanded list is limited to 8192 characters.
- `file(GLOB SRC CONFIGURE_DEPENDS "src/*.c" include/*.h)` selects files
  directly inside those directories from the verified snapshot. Only
  `*.c` and `*.h` in fixed directories are supported. The parser replaces
  `SRC` with the sorted, unique snapshot paths, matching case exactly.
  An empty match clears the previous list. The 8192-character limit
  applies here too. `CONFIGURE_DEPENDS` is optional and does not start
  a filesystem watcher. Recursive searches and other `file()` operations
  are rejected.
- In `add_compile_definitions` and `target_compile_definitions`, both
  `LEVEL=2` and `-DLEVEL=2` produce the same definition. Keep the prefix
  attached to its name. Bare `-D`, repeated prefixes and reserved
  `XOS_` or `XLC_` names are rejected. The older `add_definitions`
  declaration still requires an attached `-D` on every argument.
- `target_compile_options(app PRIVATE -Wall -DLEVEL=2)` adds `LEVEL=2`
  only to `app`. Declare the target first. Joined `-D` options follow
  ordinary definitions, with exact repeats removed from the option list.
  The parser accepts `-Wall`, `-Wextra`, `-Wpedantic` and `-pedantic`
  as advisory flags and keeps the SDK's own diagnostics. It rejects
  other flags and scopes instead of passing them to the compiler.
- CMake targets can add C sources, include directories, simple compile
  definitions, and C90, C99 or C11 feature requirements. The compiler always
  uses the project's C11 flags. A narrow gzip rule for a numbered manual page
  and its dependency-only documentation target are ignored. No compressed
  manual page is built. Other custom commands, generated C, conditional logic,
  parent-directory inputs and ambiguous build systems are unsupported.

## PC clock

The PC kernel reads the emulated [CMOS RTC](https://wiki.osdev.org/CMOS)
twice and requires matching samples outside the update interval. It assumes
UTC and a 1970-2069 two-digit year window. It accepts binary or BCD values
and 12 or 24 hour clocks. Resolution is one second. Linux calls 13, 78,
265 and 403 cover time, gettimeofday and CLOCK_REALTIME in the 32-bit and
64-bit timestamp layouts. Old layouts report EOVERFLOW past January 2038.
Non-realtime clock IDs fail. The driver neither sets the clock nor provides
a monotonic timer. This code is only linked by the PC build.

Run `python -B tests/pc_rtc.py` with GCC for rollover, leap-year,
invalid data and busy-clock checks. The [QEMU regression](aur_tinycc.md)
uses a leap-day base and verifies actual syscall results and error paths.

## Runtime scope

The automatic profile provides signed 32-bit `time_t`, `time`, `gettimeofday`
and `clock_gettime` through Linux i386 calls 13, 78 and 265. On Tang Nano 20K
these calls return `-1` with `errno == ENOSYS` because this kernel has no real
time source. Check the result before converting a timestamp. `gmtime`,
`localtime` and their reentrant variants interpret supplied dates in UTC,
including pre-epoch dates and leap years. There is no timezone or DST database.
The profile also exposes deterministic `random` and `srandom` for applications
that do not require unpredictable data. The `sprintf` macro delegates to
`snprintf` with Clang's known destination size. For destinations of unknown
size the caller must ensure sufficient space.

## Reproduce

With the kernel, pacman bootstrap, Python guest dependencies and reviewed AUR
source caches already prepared, run from the repository root.

```text
python -B tests/aur_projects.py --guest
python -B tests/aur_libc.py
python -B scripts/aur_batch.py --cache --guest qprint ddate
```

The libc check runs the same compiled ELF under Linux i386 and the emulated
Tang kernel. It checks calendar boundary values, actual Linux clock calls
and the Tang error path. The batch test installs packages using guest pacman,
checks integrity, compares program output and exit codes, then removes them.

| Cached source | Build metadata | Execution probes |
| --- | --- | --- |
| qprint 1.1-1 | configure.in and Makefile.in | Quoted-printable decode and encode from a RAMFS file, input unchanged |
| ddate 0.2.2-3 | CMakeLists.txt | Leap day in 2024, rejection in 2023 and 1 January 2026 |

Use explicit dates on Tang. The upstream program does not reliably check
a missing clock before displaying today's date. Its user-defined format
strings are outside these probes. The upstream compiler warning about
misleading indentation in `ddate.c` remains visible. Guest execution here
covers the emulator, with no physical board or storage writes required.
