# Compact i386 profile for the TinyCC compiler

[xtcc](aur_tinycc.md) is a single-threaded, integer-only compiler for
XilianOS. Its own static i386 ELF uses the compact core's `GS_TLS` extension
for TLS and register XCHG. Build the compiler with the local Zig distribution
and its matching musl sources. The compiler runs on the guest. No package
build script runs during this bootstrap.

## Guest interface

The first argument after optional `-c` is a **new** output path under
`/ram/`. Pass options after this path and before all inputs. Use one input
with `-c`, or pass multiple C, assembly and relocatable files to link.
These examples create a small two-file project in a fresh RAMFS session
after the [SDK upload](aur_tinycc.md).

```text
cd /ram
mkdir dep
write dep/foo.h int n=NUM+ONE;
write main.c #include <foo.h>
write use.c extern int n;int main(){return n;}
linux /ram/xtcc -c /ram/f.o -I/ram/dep -DNUM=41 -DONE main.c
linux /ram/xtcc /ram/demo f.o use.c
linux /ram/demo
```

The result is `Exit 42`. Include paths must be absolute, with no `..`.
Each `-D` defines an object-like macro, defaulting to 1. A macro name
contains at most 63 ASCII letters, digits or underscores and cannot start
with a digit. Options are passed as arguments directly to libtcc.
The SDK precedes explicit paths for angle includes. This prevents a local
compatibility header such as qprint's `getopt.h` from replacing the header
used inside `unistd.h`. Quoted includes search the source directory first. The SDK headers live inside xtcc
at virtual paths under `/ram/inc/`. The compiler loads their bytes into
its normal preprocessor buffers. They consume no RAMFS file descriptors
or directory entries. The shell cannot list them.

The C frontend rejects floating types, floating literals and built-in
floating constants. It reports an error before publishing the output.
The `__DATE__` and `__TIME__` macros use UTC and require a working real-time
clock. The Tang kernel lacks that clock, so using these macros there
produces a diagnostic.

## Why a separate compiler profile?

The host selects transformations in [compact.py](../ports/aur/tinycc/compact.py).
They apply to the pinned TinyCC sources in an isolated work directory.
In addition to gating floating-point syntax, the transformations remove
floating conversions from the compiler's own formatting path and avoid
linking a floating scanner just to decode the fixed version number.
The [runtime helpers](../ports/aur/tinycc/compact_rt.c) supply integer
division and remainder, heapsort and private single-threaded stream
operations. They apply to the compiler only. Do not reuse these lock or
stdio routines in a threaded runtime.

The host rebuilds selected musl units from Zig's source tree, including
startup code, integer scanning, file I/O and clock handling. It uses
[the existing i386 lowering pass](compiler.md) on generated assembly
before linking. Changes in Zig's source layout or instruction selection
can require a review before upgrading.

The build runs GNU objdump on the linked compiler, including zero runs.
It rejects unrecognised mnemonics, memory XCHG, unsupported segment
register uses and known gaps such as REP, x87, LOCK, BSR and SHLD.
The ELF layout check also enables the static GS profile.
The disassembly check covers the compiler executable. It cannot prove
control flow or guarantee the instruction set of generated programs.
Handwritten assembly, imported objects and unrestricted C operations
can still request unsupported instructions or unavailable runtime helpers.
Run only trusted sources and inspect or test each linked application.

## Reproduce

Use the [bootstrap prerequisites](aur_tinycc.md) and build the full Tang
kernel. The following regression needs Unicorn and GNU objdump.

```powershell
python -B ports/aur/tinycc/build.py
python -B tests/aur_compact_i386.py
python -B tests/aur_tinycc.py
```

The [profile test](../tests/aur_compact_i386.py) checks that the courier
embeds the audited compiler, exercises options, virtual includes and
64-bit integer constant folding, then checks diagnostics and missing
outputs on unsupported inputs. Use `--tools DIRECTORY` for a private
build containing both `xtcc.elf` and `stage.elf`. The separate
[guest integration tests](aur_tinycc.md) cover assembly, object linking,
package handling and optional RTL runs.
